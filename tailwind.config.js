/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/templates/**/*.html",
    "./app/static/app.js",
  ],
  theme: {
    extend: {
      colors: {
        ink: "#111827",
        paper: "#F7F8FA",
        surface: "#FFFFFF",
        signal: "#F6821F",
        link: "#2F6FED",
        state: {
          ok: "#1B9C6B",
          warn: "#C47A17",
          danger: "#C43B54",
          dangerStatus: "#D6455D",
        },
      },
      fontFamily: {
        sans: [
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Microsoft YaHei",
          "sans-serif",
        ],
        mono: [
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Consolas",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};
