import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1c261b",
        leaf: "#2e6d3e",
        lime: "#d8f36a",
        paper: "#f6f7f1",
        orange: "#ff744d",
      },
      boxShadow: {
        card: "0 12px 40px rgba(34, 54, 35, .08)",
      },
    },
  },
  plugins: [],
};

export default config;
