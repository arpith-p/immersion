import type { Config } from "tailwindcss";

// Restrained architectural-software palette: neutral greys, one muted accent, no gradients.
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: "#1f2328", soft: "#57606a", faint: "#8c959f" },
        paper: { DEFAULT: "#f6f7f8", raised: "#ffffff", line: "#d8dce0" },
        accent: { DEFAULT: "#2f5d62", hover: "#244a4e" },
        warn: "#9a6700",
        danger: "#b3261e",
      },
      fontFamily: { sans: ["Inter", "system-ui", "Segoe UI", "sans-serif"] },
      borderRadius: { DEFAULT: "3px" },
    },
  },
  plugins: [],
};
export default config;
