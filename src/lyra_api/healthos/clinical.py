from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any


SUPPORTED_LANGUAGES = {
    "Tamil",
    "English",
    "Hindi",
    "Telugu",
    "Malayalam",
    "Kannada",
}


REFERENCE_RANGES: dict[str, dict[str, Any]] = {
    "hemoglobin": {"aliases": ["hb", "hgb", "hemoglobin"], "low": 12.0, "high": 17.5, "unit": "g/dL"},
    "wbc": {"aliases": ["wbc", "white blood cell", "total leukocyte"], "low": 4.0, "high": 11.0, "unit": "10^3/uL"},
    "rbc": {"aliases": ["rbc", "red blood cell"], "low": 4.2, "high": 5.9, "unit": "10^6/uL"},
    "platelets": {"aliases": ["platelet", "platelets"], "low": 150.0, "high": 450.0, "unit": "10^3/uL"},
    "fasting glucose": {"aliases": ["fasting glucose", "fbs", "fasting blood sugar"], "low": 70.0, "high": 99.0, "unit": "mg/dL"},
    "random glucose": {"aliases": ["random glucose", "rbs", "random blood sugar"], "low": 70.0, "high": 140.0, "unit": "mg/dL"},
    "hba1c": {"aliases": ["hba1c", "a1c"], "low": 4.0, "high": 5.6, "unit": "%"},
    "total cholesterol": {"aliases": ["total cholesterol", "cholesterol total"], "low": 0.0, "high": 200.0, "unit": "mg/dL"},
    "ldl": {"aliases": ["ldl"], "low": 0.0, "high": 100.0, "unit": "mg/dL"},
    "hdl": {"aliases": ["hdl"], "low": 40.0, "high": 100.0, "unit": "mg/dL", "inverse_low": True},
    "triglycerides": {"aliases": ["triglyceride", "triglycerides"], "low": 0.0, "high": 150.0, "unit": "mg/dL"},
    "creatinine": {"aliases": ["creatinine"], "low": 0.6, "high": 1.3, "unit": "mg/dL"},
    "urea": {"aliases": ["urea", "blood urea"], "low": 7.0, "high": 20.0, "unit": "mg/dL"},
    "sodium": {"aliases": ["sodium", "na"], "low": 135.0, "high": 145.0, "unit": "mmol/L"},
    "potassium": {"aliases": ["potassium", "k"], "low": 3.5, "high": 5.1, "unit": "mmol/L"},
    "tsh": {"aliases": ["tsh", "thyroid stimulating hormone"], "low": 0.4, "high": 4.0, "unit": "mIU/L"},
    "alt": {"aliases": ["alt", "sgpt"], "low": 0.0, "high": 45.0, "unit": "U/L"},
    "ast": {"aliases": ["ast", "sgot"], "low": 0.0, "high": 35.0, "unit": "U/L"},
    "bilirubin": {"aliases": ["bilirubin"], "low": 0.1, "high": 1.2, "unit": "mg/dL"},
    "systolic bp": {"aliases": ["systolic bp", "systolic blood pressure"], "low": 90.0, "high": 120.0, "unit": "mmHg"},
    "diastolic bp": {"aliases": ["diastolic bp", "diastolic blood pressure"], "low": 60.0, "high": 80.0, "unit": "mmHg"},
}


DRUG_INTERACTIONS: dict[tuple[str, str], str] = {
    ("warfarin", "aspirin"): "Increased bleeding risk. Clinician review is recommended.",
    ("warfarin", "ibuprofen"): "Increased bleeding risk and stomach irritation risk.",
    ("metformin", "contrast"): "Contrast studies can increase kidney stress in patients taking metformin.",
    ("sildenafil", "nitroglycerin"): "Can cause dangerous blood pressure drops.",
    ("ace inhibitor", "potassium"): "Can increase potassium levels.",
    ("losartan", "potassium"): "Can increase potassium levels.",
    ("statin", "clarithromycin"): "Can increase statin toxicity risk.",
}


FOOD_DRUG_ALERTS: dict[str, str] = {
    "warfarin": "Keep vitamin K intake consistent; sudden large changes in leafy greens can affect INR.",
    "levothyroxine": "Take on an empty stomach and separate from calcium, iron, and soy by at least 4 hours.",
    "metformin": "Take with meals unless the prescriber gave different instructions.",
    "atorvastatin": "Avoid large amounts of grapefruit unless cleared by the prescriber.",
    "simvastatin": "Avoid grapefruit because it can raise medication levels.",
    "ciprofloxacin": "Separate from dairy, calcium, iron, zinc, and antacids.",
}


CONDITION_DIETS: dict[str, dict[str, Any]] = {
    "diabetes": {
        "focus": ["low glycemic carbohydrates", "lean protein", "high fiber vegetables"],
        "avoid": ["sugary drinks", "large refined carbohydrate portions"],
        "metrics": {"carbs_per_meal_g": 45, "fiber_g_per_day": 30, "added_sugar_g_per_day": 25},
    },
    "hypertension": {
        "focus": ["DASH-style meals", "potassium-rich foods when clinically appropriate", "low sodium choices"],
        "avoid": ["high sodium packaged foods", "frequent fried snacks"],
        "metrics": {"sodium_mg_per_day": 1500, "vegetable_servings": 5, "fruit_servings": 2},
    },
    "obesity": {
        "focus": ["protein at each meal", "high volume low calorie vegetables", "planned snacks"],
        "avoid": ["liquid calories", "unplanned grazing"],
        "metrics": {"protein_g_per_day": 90, "fiber_g_per_day": 30, "water_l_per_day": 2.5},
    },
}


VALUE_PATTERN = re.compile(
    r"(?P<name>[A-Za-z][A-Za-z0-9 /\-().%]{1,70}?)"
    r"(?:\s*[:=]\s*|\s{2,})"
    r"(?P<value>-?\d+(?:\.\d+)?)"
    r"\s*(?P<unit>[A-Za-z/%^0-9.]+)?",
)


@dataclass(frozen=True, slots=True)
class ParsedValue:
    name: str
    value: float
    unit: str | None
    reference_low: float | None
    reference_high: float | None
    reference_unit: str | None
    status: str
    explanation: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "reference_low": self.reference_low,
            "reference_high": self.reference_high,
            "reference_unit": self.reference_unit,
            "status": self.status,
            "explanation": self.explanation,
        }


def normalize_space(text: str) -> str:
    return " ".join(text.replace("\x00", " ").split())


def canonical_test_name(raw_name: str) -> str | None:
    name = normalize_space(raw_name).casefold()
    for canonical, metadata in REFERENCE_RANGES.items():
        if any(alias in name for alias in metadata["aliases"]):
            return canonical
    return None


def classify_value(name: str, value: float, unit: str | None) -> ParsedValue:
    canonical = canonical_test_name(name)
    if canonical is None:
        return ParsedValue(
            name=normalize_space(name),
            value=value,
            unit=unit,
            reference_low=None,
            reference_high=None,
            reference_unit=None,
            status="unknown_reference",
            explanation="No built-in reference range matched this value.",
        )

    metadata = REFERENCE_RANGES[canonical]
    low = float(metadata["low"])
    high = float(metadata["high"])
    status = "normal"
    if value < low:
        status = "low"
    elif value > high:
        status = "high"

    if canonical == "hdl" and value < low:
        explanation = "HDL is below the common desirable range."
    elif status == "normal":
        explanation = f"{canonical} is within the common adult reference range."
    elif status == "low":
        explanation = f"{canonical} is below the common adult reference range."
    else:
        explanation = f"{canonical} is above the common adult reference range."

    return ParsedValue(
        name=canonical,
        value=value,
        unit=unit or metadata.get("unit"),
        reference_low=low,
        reference_high=high,
        reference_unit=metadata.get("unit"),
        status=status,
        explanation=explanation,
    )


def parse_report_values(text: str) -> list[dict[str, Any]]:
    parsed: list[ParsedValue] = []
    seen: set[tuple[str, float]] = set()
    for line in text.splitlines():
        clean_line = normalize_space(line)
        if not clean_line:
            continue
        for match in VALUE_PATTERN.finditer(clean_line):
            name = match.group("name").strip(" -")
            try:
                value = float(match.group("value"))
            except ValueError:
                continue
            if len(name) > 80 or not canonical_test_name(name):
                continue
            item = classify_value(name, value, match.group("unit"))
            key = (item.name, item.value)
            if key not in seen:
                seen.add(key)
                parsed.append(item)
    return [item.as_dict() for item in parsed]


def patient_report_explanation(values: list[dict[str, Any]]) -> str:
    abnormal = [item for item in values if item["status"] in {"low", "high"}]
    if not values:
        return (
            "LYRA could not identify standard lab values in this report. "
            "A clinician should review the original document."
        )
    if not abnormal:
        return (
            "The recognized values are within common adult reference ranges. "
            "Reference ranges can vary by lab, age, sex, pregnancy status, and clinical context."
        )
    lines = [
        "LYRA found values outside common adult reference ranges. This is not a diagnosis.",
    ]
    for item in abnormal:
        lines.append(
            f"- {item['name']}: {item['value']} {item.get('unit') or ''} is {item['status']}. {item['explanation']}"
        )
    lines.append("Please review these results with a licensed clinician.")
    return "\n".join(lines)


def doctor_report_summary(values: list[dict[str, Any]], extracted_text: str) -> str:
    abnormal = [item for item in values if item["status"] in {"low", "high"}]
    unknown = [item for item in values if item["status"] == "unknown_reference"]
    lines = [
        "Report interpretation summary",
        f"Recognized values: {len(values)}",
        f"Abnormal recognized values: {len(abnormal)}",
    ]
    if abnormal:
        lines.append("Abnormal values:")
        for item in abnormal:
            lines.append(
                f"- {item['name']}: {item['value']} {item.get('unit') or ''}; ref {item['reference_low']}-{item['reference_high']} {item.get('reference_unit') or ''}; {item['status']}"
            )
    if unknown:
        lines.append(f"Values without built-in reference match: {len(unknown)}")
    lines.append(f"Extracted text characters: {len(extracted_text)}")
    return "\n".join(lines)


def extract_text_from_pdf_bytes(content: bytes) -> str:
    try:
        from pypdf import PdfReader
    except Exception as error:  # pragma: no cover - dependency is installed in deployment
        raise RuntimeError("pypdf is required for PDF extraction.") from error

    reader = PdfReader(BytesIO(content))
    texts = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(texts).strip()


def extract_text_from_image_bytes(content: bytes) -> str:
    try:
        import pytesseract
        from PIL import Image
    except Exception as error:
        raise RuntimeError(
            "Image OCR requires Pillow, pytesseract, and a Tesseract runtime."
        ) from error

    with Image.open(BytesIO(content)) as image:
        return str(pytesseract.image_to_string(image)).strip()


def extract_text_from_upload(content: bytes, filename: str | None, content_type: str | None) -> str:
    clean_type = (content_type or "").split(";", 1)[0].lower()
    suffix = Path(filename or "").suffix.lower()
    if clean_type == "application/pdf" or suffix == ".pdf":
        return extract_text_from_pdf_bytes(content)
    if clean_type.startswith("image/") or suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        return extract_text_from_image_bytes(content)
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("latin-1", errors="ignore")


SOAP_LABEL_RE = re.compile(
    r"\b(subjective|objective|assessment|impression|plan)\s*:",
    re.IGNORECASE,
)


def _soap_segments(text: str) -> list[str]:
    segments: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        clean = sentence.strip()
        if not clean:
            continue
        matches = list(SOAP_LABEL_RE.finditer(clean))
        if not matches:
            segments.append(clean)
            continue
        if matches[0].start() > 0:
            prefix = clean[: matches[0].start()].strip(" .")
            if prefix:
                segments.append(prefix)
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(clean)
            segment = clean[match.start() : end].strip(" .")
            if segment:
                segments.append(segment)
    return segments


def _strip_soap_label(sentence: str) -> tuple[str | None, str]:
    match = SOAP_LABEL_RE.match(sentence.strip())
    if match is None:
        return None, sentence.strip()
    label = match.group(1).casefold()
    if label == "impression":
        label = "assessment"
    return label, sentence[match.end() :].strip(" -:")


def build_soap_note(transcript: str) -> dict[str, Any]:
    lines = [normalize_space(line) for line in transcript.splitlines() if normalize_space(line)]
    text = " ".join(lines) or normalize_space(transcript)
    subjective: list[str] = []
    objective: list[str] = []
    assessment: list[str] = []
    plan: list[str] = []

    for sentence in _soap_segments(text):
        s = sentence.strip()
        label, content = _strip_soap_label(s)
        s = content or s
        low = s.casefold()
        if not s:
            continue
        if label == "subjective":
            subjective.append(s)
        elif label == "objective":
            objective.append(s)
        elif label == "assessment":
            assessment.append(s)
        elif label == "plan":
            plan.append(s)
        elif any(term in low for term in ["reports", "complains", "symptom", "pain", "fever", "cough", "history", "fatigue", "thirst"]):
            subjective.append(s)
        elif any(term in low for term in ["diagnosis", "impression", "assessment", "likely", "consistent with"]):
            assessment.append(s)
        elif any(term in low for term in ["plan", "start", "continue", "follow", "review", "prescribe", "advised", "counselling", "counseling"]):
            plan.append(s)
        elif any(term in low for term in ["bp", "pulse", "temperature", "exam", "spo2", "weight", "lab", "glucose", "ldl"]):
            objective.append(s)

    if not subjective:
        subjective.append(text[:700])
    if not objective:
        objective.append("Objective findings not clearly stated in the transcript.")
    if not assessment:
        assessment.append("Assessment requires clinician confirmation.")
    if not plan:
        plan.append("Plan not clearly stated; confirm next steps with the clinician.")

    return {
        "subjective": subjective[:8],
        "objective": objective[:8],
        "assessment": assessment[:8],
        "plan": plan[:8],
        "safety_note": "AI-generated clinical documentation requires clinician review before signing.",
    }


def consultation_summary(soap: dict[str, Any]) -> str:
    return "\n".join(
        [
            "Consultation summary",
            f"Subjective: {soap['subjective'][0]}",
            f"Objective: {soap['objective'][0]}",
            f"Assessment: {soap['assessment'][0]}",
            f"Plan: {soap['plan'][0]}",
            soap["safety_note"],
        ]
    )


def interaction_alerts(existing_medications: list[str], candidate: str) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    candidate_key = candidate.casefold()
    for existing in existing_medications:
        existing_key = existing.casefold()
        for (left, right), message in DRUG_INTERACTIONS.items():
            if (
                left in existing_key
                and right in candidate_key
                or right in existing_key
                and left in candidate_key
            ):
                alerts.append(
                    {
                        "medication_a": existing,
                        "medication_b": candidate,
                        "severity": "review",
                        "message": message,
                    }
                )
    return alerts


def food_alert_for_medication(name: str) -> list[dict[str, str]]:
    clean = name.casefold()
    return [
        {"medication": key, "severity": "review", "message": message}
        for key, message in FOOD_DRUG_ALERTS.items()
        if key in clean
    ]


def personalized_diet(condition: str, patient_context: dict[str, Any] | None = None) -> dict[str, Any]:
    normalized = condition.strip().casefold()
    template = CONDITION_DIETS.get(normalized, CONDITION_DIETS.get("diabetes"))
    context = patient_context or {}
    meals = [
        {
            "meal": "breakfast",
            "recommendation": "Protein-rich breakfast with high fiber carbohydrates and unsweetened drink.",
        },
        {
            "meal": "lunch",
            "recommendation": "Half plate non-starchy vegetables, quarter lean protein, quarter whole grain or millet.",
        },
        {
            "meal": "dinner",
            "recommendation": "Light balanced dinner with vegetables and portion-controlled carbohydrates.",
        },
        {
            "meal": "snacks",
            "recommendation": "Use planned snacks such as fruit, curd, nuts, sprouts, or boiled egg based on preferences.",
        },
    ]
    return {
        "condition": condition,
        "focus": template["focus"],
        "avoid": template["avoid"],
        "meals": meals,
        "patient_context": context,
        "clinical_note": "Diet plans should be adjusted for kidney disease, pregnancy, allergies, culture, budget, and clinician advice.",
    }


def nutrition_targets(condition: str) -> dict[str, Any]:
    normalized = condition.strip().casefold()
    template = CONDITION_DIETS.get(normalized, CONDITION_DIETS["diabetes"])
    return {
        "condition": condition,
        "targets": template["metrics"],
        "dashboard": [
            {"metric": key, "target": value}
            for key, value in template["metrics"].items()
        ],
    }


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_simple_pdf(title: str, sections: list[tuple[str, str]]) -> bytes:
    lines = [title, ""]
    for heading, body in sections:
        lines.extend([heading, *body.splitlines(), ""])
    y = 780
    commands = ["BT", "/F1 12 Tf", "50 800 Td"]
    for line in lines:
        safe = _pdf_escape(line[:110])
        commands.append(f"0 -16 Td ({safe}) Tj")
        y -= 16
        if y < 60:
            commands.append("0 -16 Td (Continued on exported JSON for full content.) Tj")
            break
    commands.append("ET")
    stream = "\n".join(commands).encode("utf-8")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"5 0 obj << /Length " + str(len(stream)).encode("ascii") + b" >> stream\n" + stream + b"\nendstream endobj\n",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(output))
        output.extend(obj)
    xref_at = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode("ascii")
    )
    return bytes(output)


def html_summary(title: str, body: str) -> str:
    return f"<h1>{escape(title)}</h1><pre>{escape(body)}</pre>"
