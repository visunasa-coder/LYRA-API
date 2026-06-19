import { useEffect, useMemo, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  Activity,
  Bell,
  CalendarClock,
  FileText,
  HeartPulse,
  Languages,
  LogOut,
  Pill,
  Salad,
  ShieldCheck,
  Stethoscope,
  Upload,
  Users,
  Video,
} from "lucide-react";

type User = {
  id: string;
  email: string;
  full_name: string;
  role: "admin" | "doctor" | "patient" | "caregiver";
};

type Patient = {
  id: string;
  external_id: string | null;
  demographics: Record<string, unknown>;
};

type ReportValue = {
  name: string;
  value: number;
  unit?: string;
  reference_low?: number;
  reference_high?: number;
  status: string;
  explanation: string;
};

type Report = {
  id: string;
  values: ReportValue[];
  patient_explanation: string;
  doctor_summary: string;
};

type ScribeNote = {
  id: string;
  soap: Record<string, string[] | string>;
  summary: string;
};

type Medication = {
  id: string;
  name: string;
  dosage: string;
  interactions: Array<Record<string, string>>;
  food_alerts: Array<Record<string, string>>;
};

type Reminder = {
  id: string;
  reminder_type: string;
  scheduled_at: string;
  message: string;
};

type DietPlan = {
  id: string;
  condition: string;
  plan: Record<string, unknown>;
  nutrition: { targets?: Record<string, number> };
};

type TelemedicineSession = {
  id: string;
  video_room_id: string;
  access_token?: string;
  status: string;
};

type CaregiverAlert = {
  id: string;
  alert_type: string;
  severity: string;
  message: string;
};

type TabKey =
  | "patients"
  | "reports"
  | "history"
  | "scribe"
  | "translator"
  | "medications"
  | "diet"
  | "telemedicine"
  | "caregivers";

const DEFAULT_API_BASE = "http://127.0.0.1:8000";
const configuredApiBase =
  import.meta.env.VITE_API_BASE_URL ??
  import.meta.env.VITE_LYRA_API_BASE_URL ??
  DEFAULT_API_BASE;
const API_BASE = configuredApiBase.replace(/\/+$/, "");

const tabs: Array<{ key: TabKey; label: string; icon: typeof Activity }> = [
  { key: "patients", label: "Patients", icon: HeartPulse },
  { key: "reports", label: "Reports", icon: FileText },
  { key: "history", label: "History", icon: Activity },
  { key: "scribe", label: "Scribe", icon: Stethoscope },
  { key: "translator", label: "Translator", icon: Languages },
  { key: "medications", label: "Medications", icon: Pill },
  { key: "diet", label: "Dietetics", icon: Salad },
  { key: "telemedicine", label: "Telemedicine", icon: Video },
  { key: "caregivers", label: "Caregivers", icon: Users },
];

function patientName(patient?: Patient | null) {
  const value = patient?.demographics?.name;
  return typeof value === "string" && value.trim() ? value : "Selected patient";
}

function registrationDowngradeNotice(requestedRole: string, actualRole: User["role"]) {
  if (actualRole !== "patient") return undefined;
  if (requestedRole === "doctor") {
    return "Doctor registration requires admin approval. Your account was created as a patient.";
  }
  if (requestedRole === "admin") {
    return "Admin registration requires admin approval. Your account was created as a patient.";
  }
  return undefined;
}

async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const detail = data?.detail ?? "Request failed";
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data as T;
}

async function download(path: string, token: string, filename: string) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error("Export failed");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function Field(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  textarea?: boolean;
}) {
  const cls =
    "focus-ring w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900";
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-500">
        {props.label}
      </span>
      {props.textarea ? (
        <textarea
          className={`${cls} min-h-28 resize-y`}
          value={props.value}
          onChange={(event) => props.onChange(event.target.value)}
        />
      ) : (
        <input
          className={cls}
          type={props.type ?? "text"}
          value={props.value}
          onChange={(event) => props.onChange(event.target.value)}
        />
      )}
    </label>
  );
}

function SelectField(props: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-500">
        {props.label}
      </span>
      <select
        className="focus-ring w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
        value={props.value}
        onChange={(event) => props.onChange(event.target.value)}
      >
        {props.options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    </label>
  );
}

function Button(props: {
  children: ReactNode;
  onClick?: () => void;
  type?: "button" | "submit";
  variant?: "primary" | "secondary" | "danger";
}) {
  const tone =
    props.variant === "secondary"
      ? "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
      : props.variant === "danger"
        ? "border-lyra-rose bg-lyra-rose text-white hover:bg-rose-700"
        : "border-lyra-teal bg-lyra-teal text-white hover:bg-teal-700";
  return (
    <button
      type={props.type ?? "button"}
      onClick={props.onClick}
      className={`focus-ring inline-flex h-10 items-center justify-center gap-2 rounded-md border px-4 text-sm font-semibold ${tone}`}
    >
      {props.children}
    </button>
  );
}

function Panel(props: { title: string; icon: typeof Activity; children: ReactNode }) {
  const Icon = props.icon;
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex items-center gap-2">
        <Icon className="h-5 w-5 text-lyra-teal" />
        <h2 className="text-lg font-semibold text-slate-950">{props.title}</h2>
      </div>
      {props.children}
    </section>
  );
}

function AuthScreen(props: { onAuth: (token: string, user: User, notice?: string) => void }) {
  const [mode, setMode] = useState<"login" | "register">("register");
  const [email, setEmail] = useState("doctor@lyra.local");
  const [password, setPassword] = useState("change-this-password");
  const [fullName, setFullName] = useState("LYRA Doctor");
  const [role, setRole] = useState("doctor");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const payload =
        mode === "register"
          ? { tenant_name: "LYRA HealthOS", email, password, full_name: fullName, role }
          : { email, password };
      const result = await api<{ access_token: string; user: User }>(
        `/v1/healthos/auth/${mode}`,
        null,
        { method: "POST", body: JSON.stringify(payload) },
      );
      const notice = mode === "register" ? registrationDowngradeNotice(role, result.user.role) : undefined;
      props.onAuth(result.access_token, result.user, notice);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    }
  }

  return (
    <main className="min-h-screen bg-slate-100 p-4">
      <div className="mx-auto grid min-h-[calc(100vh-2rem)] max-w-5xl place-items-center">
        <form onSubmit={submit} className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-6 flex items-center gap-3">
            <div className="grid h-11 w-11 place-items-center rounded-md bg-lyra-mint text-lyra-teal">
              <HeartPulse className="h-6 w-6" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-slate-950">LYRA HealthOS</h1>
              <p className="text-sm text-slate-500">Clinical copilot workspace</p>
            </div>
          </div>
          <div className="mb-4 grid grid-cols-2 rounded-md border border-slate-200 p-1">
            {(["register", "login"] as const).map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setMode(item)}
                className={`rounded px-3 py-2 text-sm font-semibold ${mode === item ? "bg-lyra-ink text-white" : "text-slate-600"}`}
              >
                {item === "register" ? "Register" : "Login"}
              </button>
            ))}
          </div>
          <div className="space-y-4">
            {mode === "register" && (
              <>
                <Field label="Full name" value={fullName} onChange={setFullName} />
                <SelectField
                  label="Role"
                  value={role}
                  options={["doctor", "patient", "caregiver", "admin"]}
                  onChange={setRole}
                />
              </>
            )}
            <Field label="Email" value={email} onChange={setEmail} />
            <Field label="Password" type="password" value={password} onChange={setPassword} />
            {error && <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>}
            <Button type="submit">
              <ShieldCheck className="h-4 w-4" />
              Continue
            </Button>
          </div>
        </form>
      </div>
    </main>
  );
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("healthos_token"));
  const [user, setUser] = useState<User | null>(() => {
    const cached = localStorage.getItem("healthos_user");
    return cached ? (JSON.parse(cached) as User) : null;
  });
  const [tab, setTab] = useState<TabKey>("patients");
  const [patients, setPatients] = useState<Patient[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState("");
  const [message, setMessage] = useState("");

  const selectedPatient = useMemo(
    () => patients.find((patient) => patient.id === selectedPatientId) ?? null,
    [patients, selectedPatientId],
  );

  async function refreshPatients(activeToken = token) {
    if (!activeToken) return;
    const result = await api<Patient[]>("/v1/healthos/patients", activeToken);
    setPatients(result);
    if (!selectedPatientId && result[0]) setSelectedPatientId(result[0].id);
  }

  useEffect(() => {
    refreshPatients().catch((error) => setMessage(error.message));
  }, [token]);

  if (!token || !user) {
    return (
      <AuthScreen
        onAuth={(nextToken, nextUser, notice) => {
          localStorage.setItem("healthos_token", nextToken);
          localStorage.setItem("healthos_user", JSON.stringify(nextUser));
          setToken(nextToken);
          setUser(nextUser);
          setMessage(notice ?? "");
        }}
      />
    );
  }

  function logout() {
    localStorage.removeItem("healthos_token");
    localStorage.removeItem("healthos_user");
    setToken(null);
    setUser(null);
    setMessage("");
  }

  return (
    <main className="min-h-screen bg-slate-100 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4">
          <div className="flex items-center gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-md bg-lyra-mint text-lyra-teal">
              <HeartPulse className="h-6 w-6" />
            </div>
            <div>
              <div className="text-lg font-bold text-slate-950">LYRA HealthOS</div>
              <div className="text-xs text-slate-500">{user.full_name} · {user.role}</div>
            </div>
          </div>
          <Button variant="secondary" onClick={logout}>
            <LogOut className="h-4 w-4" />
            Logout
          </Button>
        </div>
      </header>

      <div className="mx-auto grid max-w-7xl grid-cols-1 gap-4 px-4 py-4 lg:grid-cols-[240px_1fr]">
        <aside className="rounded-lg border border-slate-200 bg-white p-2 shadow-sm lg:sticky lg:top-4 lg:h-fit">
          {tabs.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                onClick={() => setTab(item.key)}
                className={`focus-ring mb-1 flex h-11 w-full items-center gap-3 rounded-md px-3 text-left text-sm font-semibold ${
                  tab === item.key ? "bg-lyra-ink text-white" : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </button>
            );
          })}
        </aside>

        <div className="space-y-4">
          <div className="grid gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-[1fr_280px]">
            <div>
              <div className="text-sm font-semibold text-slate-500">Current patient</div>
              <div className="mt-1 text-2xl font-bold text-slate-950">{patientName(selectedPatient)}</div>
            </div>
            <select
              className="focus-ring h-11 rounded-md border border-slate-300 bg-white px-3 text-sm"
              value={selectedPatientId}
              onChange={(event) => setSelectedPatientId(event.target.value)}
            >
              <option value="">No patient selected</option>
              {patients.map((patient) => (
                <option key={patient.id} value={patient.id}>
                  {patientName(patient)}
                </option>
              ))}
            </select>
          </div>

          {message && <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">{message}</div>}

          {tab === "patients" && (
            <PatientsPage token={token} onRefresh={() => refreshPatients()} />
          )}
          {tab === "reports" && selectedPatientId && <ReportsPage token={token} patientId={selectedPatientId} />}
          {tab === "history" && selectedPatientId && <HistoryPage token={token} patientId={selectedPatientId} />}
          {tab === "scribe" && selectedPatientId && <ScribePage token={token} patientId={selectedPatientId} />}
          {tab === "translator" && selectedPatientId && <TranslatorPage token={token} patientId={selectedPatientId} />}
          {tab === "medications" && selectedPatientId && <MedicationPage token={token} patientId={selectedPatientId} />}
          {tab === "diet" && selectedPatientId && <DietPage token={token} patientId={selectedPatientId} />}
          {tab === "telemedicine" && selectedPatientId && <TelemedicinePage token={token} patientId={selectedPatientId} />}
          {tab === "caregivers" && selectedPatientId && <CaregiverPage token={token} patientId={selectedPatientId} />}
        </div>
      </div>
    </main>
  );
}

function PatientsPage(props: { token: string; onRefresh: () => void }) {
  const [name, setName] = useState("Anita Kumar");
  const [age, setAge] = useState("52");
  const [sex, setSex] = useState("female");
  const [externalId, setExternalId] = useState("MRN-001");

  async function submit(event: FormEvent) {
    event.preventDefault();
    await api<Patient>("/v1/healthos/patients", props.token, {
      method: "POST",
      body: JSON.stringify({
        external_id: externalId,
        demographics: { name, age: Number(age), sex },
      }),
    });
    props.onRefresh();
  }

  return (
    <Panel title="Patient Registry" icon={HeartPulse}>
      <form onSubmit={submit} className="grid gap-4 md:grid-cols-4">
        <Field label="Name" value={name} onChange={setName} />
        <Field label="Age" value={age} onChange={setAge} />
        <SelectField label="Sex" value={sex} options={["female", "male", "other"]} onChange={setSex} />
        <Field label="External ID" value={externalId} onChange={setExternalId} />
        <div className="md:col-span-4">
          <Button type="submit">
            <Upload className="h-4 w-4" />
            Save patient
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ReportsPage(props: { token: string; patientId: string }) {
  const [text, setText] = useState("Hemoglobin: 10.2 g/dL\nFasting glucose: 132 mg/dL");
  const [report, setReport] = useState<Report | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = new FormData();
    body.set("patient_id", props.patientId);
    body.set("report_text", text);
    setReport(await api<Report>("/v1/healthos/reports/interpret", props.token, { method: "POST", body }));
  }

  return (
    <Panel title="Medical Report Interpreter" icon={FileText}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Report text" value={text} onChange={setText} textarea />
        <Button type="submit">
          <FileText className="h-4 w-4" />
          Interpret
        </Button>
      </form>
      {report && (
        <div className="mt-5 grid gap-4 lg:grid-cols-2">
          <div className="rounded-md border border-slate-200 p-4">
            <h3 className="mb-3 font-semibold">Values</h3>
            <div className="space-y-2">
              {report.values.map((item) => (
                <div key={`${item.name}-${item.value}`} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 text-sm">
                  <span>{item.name}</span>
                  <span className={item.status === "normal" ? "text-emerald-700" : "font-semibold text-lyra-rose"}>
                    {item.value} {item.unit} · {item.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
          <div className="rounded-md border border-slate-200 p-4">
            <h3 className="mb-3 font-semibold">Summaries</h3>
            <pre className="whitespace-pre-wrap text-sm text-slate-700">{report.patient_explanation}</pre>
            <pre className="mt-4 whitespace-pre-wrap border-t border-slate-200 pt-4 text-sm text-slate-700">{report.doctor_summary}</pre>
          </div>
        </div>
      )}
    </Panel>
  );
}

function HistoryPage(props: { token: string; patientId: string }) {
  const [kind, setKind] = useState("diagnosis");
  const [title, setTitle] = useState("Type 2 diabetes");
  const [timeline, setTimeline] = useState<Array<{ id: string; event_type: string; title: string }>>([]);

  async function refresh() {
    setTimeline(
      await api<Array<{ id: string; event_type: string; title: string }>>(
        `/v1/healthos/patients/${props.patientId}/timeline`,
        props.token,
      ),
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    await api(`/v1/healthos/patients/${props.patientId}/history`, props.token, {
      method: "POST",
      body: JSON.stringify({ kind, title, details: { source: "frontend" } }),
    });
    refresh();
  }

  useEffect(() => {
    refresh().catch(() => undefined);
  }, [props.patientId]);

  return (
    <Panel title="Patient History Timeline" icon={Activity}>
      <form onSubmit={submit} className="mb-5 grid gap-4 md:grid-cols-[180px_1fr_auto]">
        <SelectField label="Type" value={kind} options={["diagnosis", "allergy", "medication", "surgery", "report", "note"]} onChange={setKind} />
        <Field label="Title" value={title} onChange={setTitle} />
        <div className="flex items-end">
          <Button type="submit">Add</Button>
        </div>
      </form>
      <div className="space-y-2">
        {timeline.map((event) => (
          <div key={event.id} className="rounded-md border border-slate-200 px-3 py-2 text-sm">
            <span className="mr-2 rounded bg-slate-100 px-2 py-1 text-xs font-semibold">{event.event_type}</span>
            {event.title}
          </div>
        ))}
      </div>
    </Panel>
  );
}

function ScribePage(props: { token: string; patientId: string }) {
  const [transcript, setTranscript] = useState("Patient reports fever and cough. BP 128/82. Assessment likely viral URI. Plan: fluids and follow up.");
  const [note, setNote] = useState<ScribeNote | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = new FormData();
    body.set("patient_id", props.patientId);
    body.set("transcript_text", transcript);
    setNote(await api<ScribeNote>("/v1/healthos/scribe/notes", props.token, { method: "POST", body }));
  }

  return (
    <Panel title="AI Medical Scribe" icon={Stethoscope}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Consultation transcript" value={transcript} onChange={setTranscript} textarea />
        <Button type="submit">
          <Stethoscope className="h-4 w-4" />
          Generate SOAP
        </Button>
      </form>
      {note && (
        <div className="mt-5 rounded-md border border-slate-200 p-4">
          <pre className="whitespace-pre-wrap text-sm text-slate-700">{note.summary}</pre>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => download(`/v1/healthos/scribe/notes/${note.id}/export.json`, props.token, `lyra-scribe-${note.id}.json`)}>
              Export JSON
            </Button>
            <Button variant="secondary" onClick={() => download(`/v1/healthos/scribe/notes/${note.id}/export.pdf`, props.token, `lyra-scribe-${note.id}.pdf`)}>
              Export PDF
            </Button>
          </div>
        </div>
      )}
    </Panel>
  );
}

function TranslatorPage(props: { token: string; patientId: string }) {
  const [conversationId, setConversationId] = useState("");
  const [text, setText] = useState("Take this medicine after food.");
  const [target, setTarget] = useState("Tamil");
  const [turns, setTurns] = useState<Array<{ id: string; original: string; translated: string; provider: string }>>([]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    let activeId = conversationId;
    if (!activeId) {
      const conversation = await api<{ id: string }>("/v1/healthos/translate/conversations", props.token, {
        method: "POST",
        body: JSON.stringify({ patient_id: props.patientId, mode: "patient", source_lang: "English", target_lang: target }),
      });
      activeId = conversation.id;
      setConversationId(activeId);
    }
    await api(`/v1/healthos/translate/conversations/${activeId}/turns`, props.token, {
      method: "POST",
      body: JSON.stringify({ text, speaker_role: "doctor", target_lang: target }),
    });
    setTurns(
      await api<Array<{ id: string; original: string; translated: string; provider: string }>>(
        `/v1/healthos/translate/conversations/${activeId}/transcript`,
        props.token,
      ),
    );
  }

  return (
    <Panel title="Multilingual Medical Translator" icon={Languages}>
      <form onSubmit={submit} className="grid gap-4 md:grid-cols-[1fr_180px_auto]">
        <Field label="Text" value={text} onChange={setText} />
        <SelectField label="Target" value={target} options={["Tamil", "English", "Hindi", "Telugu", "Malayalam", "Kannada"]} onChange={setTarget} />
        <div className="flex items-end">
          <Button type="submit">Translate</Button>
        </div>
      </form>
      <div className="mt-5 space-y-2">
        {turns.map((turn) => (
          <div key={turn.id} className="rounded-md border border-slate-200 p-3 text-sm">
            <div className="font-semibold">{turn.original}</div>
            <div className="mt-1 text-lyra-teal">{turn.translated}</div>
            <div className="mt-1 text-xs text-slate-500">{turn.provider}</div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function MedicationPage(props: { token: string; patientId: string }) {
  const [name, setName] = useState("Warfarin");
  const [dosage, setDosage] = useState("5 mg");
  const [medications, setMedications] = useState<Medication[]>([]);
  const [reminderAt, setReminderAt] = useState("2026-06-19T08:00");
  const [reminders, setReminders] = useState<Reminder[]>([]);

  async function refresh() {
    setMedications(await api<Medication[]>(`/v1/healthos/patients/${props.patientId}/medications`, props.token));
    setReminders(
      await api<Reminder[]>(
        `/v1/healthos/patients/${props.patientId}/reminders?due_before=2030-01-01T00:00:00Z`,
        props.token,
      ),
    );
  }

  async function addMedication(event: FormEvent) {
    event.preventDefault();
    await api("/v1/healthos/medications", props.token, {
      method: "POST",
      body: JSON.stringify({ patient_id: props.patientId, name, dosage, schedule: { times: ["08:00"] } }),
    });
    refresh();
  }

  async function addReminder() {
    const med = medications[0];
    if (!med) return;
    await api("/v1/healthos/reminders", props.token, {
      method: "POST",
      body: JSON.stringify({
        patient_id: props.patientId,
        medication_id: med.id,
        reminder_type: "medication",
        scheduled_at: new Date(reminderAt).toISOString(),
        message: `Take ${med.name} ${med.dosage}`,
      }),
    });
    refresh();
  }

  useEffect(() => {
    refresh().catch(() => undefined);
  }, [props.patientId]);

  return (
    <Panel title="Medication Management" icon={Pill}>
      <form onSubmit={addMedication} className="grid gap-4 md:grid-cols-[1fr_180px_auto]">
        <Field label="Medication" value={name} onChange={setName} />
        <Field label="Dosage" value={dosage} onChange={setDosage} />
        <div className="flex items-end">
          <Button type="submit">Save</Button>
        </div>
      </form>
      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          {medications.map((item) => (
            <div key={item.id} className="rounded-md border border-slate-200 p-3 text-sm">
              <div className="font-semibold">{item.name} · {item.dosage}</div>
              {[...item.interactions, ...item.food_alerts].map((alert, index) => (
                <div key={index} className="mt-2 rounded bg-amber-50 px-2 py-1 text-amber-800">{alert.message}</div>
              ))}
            </div>
          ))}
        </div>
        <div className="rounded-md border border-slate-200 p-4">
          <div className="mb-3 flex items-center gap-2 font-semibold">
            <Bell className="h-4 w-4 text-lyra-amber" />
            Reminders
          </div>
          <Field label="Schedule" type="datetime-local" value={reminderAt} onChange={setReminderAt} />
          <div className="mt-3">
            <Button variant="secondary" onClick={addReminder}>Schedule</Button>
          </div>
          <div className="mt-4 space-y-2">
            {reminders.map((item) => (
              <div key={item.id} className="text-sm text-slate-700">{item.message}</div>
            ))}
          </div>
        </div>
      </div>
    </Panel>
  );
}

function DietPage(props: { token: string; patientId: string }) {
  const [condition, setCondition] = useState("diabetes");
  const [plans, setPlans] = useState<DietPlan[]>([]);

  async function createPlan() {
    await api("/v1/healthos/diet/plans", props.token, {
      method: "POST",
      body: JSON.stringify({ patient_id: props.patientId, condition }),
    });
    setPlans(await api<DietPlan[]>(`/v1/healthos/patients/${props.patientId}/diet/plans`, props.token));
  }

  return (
    <Panel title="Dietetics" icon={Salad}>
      <div className="grid gap-4 md:grid-cols-[240px_auto]">
        <SelectField label="Condition" value={condition} options={["diabetes", "hypertension", "obesity"]} onChange={setCondition} />
        <div className="flex items-end">
          <Button onClick={createPlan}>Generate plan</Button>
        </div>
      </div>
      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        {plans.map((item) => (
          <div key={item.id} className="rounded-md border border-slate-200 p-4 text-sm">
            <div className="mb-2 font-semibold">{item.condition}</div>
            {Object.entries(item.nutrition.targets ?? {}).map(([key, value]) => (
              <div key={key} className="flex justify-between border-t border-slate-100 py-2">
                <span>{key}</span>
                <span className="font-semibold">{value}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </Panel>
  );
}

function TelemedicinePage(props: { token: string; patientId: string }) {
  const [sessions, setSessions] = useState<TelemedicineSession[]>([]);

  async function createSession() {
    const session = await api<TelemedicineSession>("/v1/healthos/telemedicine/sessions", props.token, {
      method: "POST",
      body: JSON.stringify({ patient_id: props.patientId, report_ids: [] }),
    });
    setSessions([session, ...sessions]);
  }

  return (
    <Panel title="Telemedicine" icon={Video}>
      <Button onClick={createSession}>
        <CalendarClock className="h-4 w-4" />
        Create session
      </Button>
      <div className="mt-5 space-y-2">
        {sessions.map((item) => (
          <div key={item.id} className="rounded-md border border-slate-200 p-3 text-sm">
            <div className="font-semibold">{item.video_room_id}</div>
            <div className="text-slate-500">{item.status}</div>
            {item.access_token && <code className="mt-2 block rounded bg-slate-100 px-2 py-1 text-xs">{item.access_token}</code>}
          </div>
        ))}
      </div>
    </Panel>
  );
}

function CaregiverPage(props: { token: string; patientId: string }) {
  const [name, setName] = useState("Ravi Kumar");
  const [relationship, setRelationship] = useState("son");
  const [alerts, setAlerts] = useState<CaregiverAlert[]>([]);

  async function addContact(event: FormEvent) {
    event.preventDefault();
    await api("/v1/healthos/caregivers", props.token, {
      method: "POST",
      body: JSON.stringify({ patient_id: props.patientId, name, relationship }),
    });
  }

  async function addAlert() {
    const alert = await api<CaregiverAlert>("/v1/healthos/caregiver-alerts", props.token, {
      method: "POST",
      body: JSON.stringify({
        patient_id: props.patientId,
        alert_type: "missed_medication",
        severity: "warning",
        message: "Medication adherence notification created.",
      }),
    });
    setAlerts([alert, ...alerts]);
  }

  return (
    <Panel title="Family / Caregiver Portal" icon={Users}>
      <form onSubmit={addContact} className="grid gap-4 md:grid-cols-[1fr_180px_auto]">
        <Field label="Name" value={name} onChange={setName} />
        <Field label="Relationship" value={relationship} onChange={setRelationship} />
        <div className="flex items-end">
          <Button type="submit">Save contact</Button>
        </div>
      </form>
      <div className="mt-5">
        <Button variant="secondary" onClick={addAlert}>
          <Bell className="h-4 w-4" />
          Create alert
        </Button>
      </div>
      <div className="mt-4 space-y-2">
        {alerts.map((alert) => (
          <div key={alert.id} className="rounded-md border border-slate-200 p-3 text-sm">
            <span className="font-semibold">{alert.severity}</span> · {alert.message}
          </div>
        ))}
      </div>
    </Panel>
  );
}
