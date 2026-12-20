/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#090b0f",
        surface: "#11151c",
        panel: "#171c26",
        border: "#252c3a",
        accent: "#38bdf8",
        emerald: "#34d399",
        amber: "#fbbf24",
      },
    },
  },
  plugins: [],
};
