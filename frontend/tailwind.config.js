/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      colors: {
        lyra: {
          ink: "#14213d",
          teal: "#007f7a",
          mint: "#d7f5e8",
          blue: "#1d4ed8",
          amber: "#f59e0b",
          rose: "#e11d48"
        }
      }
    }
  },
  plugins: [],
};
