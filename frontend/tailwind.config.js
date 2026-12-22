/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        canvas: "#FAFAF7",
        surface: "#FFFFFF",
        ink: "#111318",
        muted: "#555B66",
        line: "#E4E4DE",
        accent: "#1E40AF",
        "accent-hover": "#1D4ED8",
        pass: "#0F766E",
        warn: "#B45309",
      },
    },
  },
  plugins: [],
};
