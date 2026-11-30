import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        cv: {
          dark: "#121217",
          surface: "#1A1A24",
          border: "#2B2B3A",
          accent: "#38BDF8",
          muted: "#9A9AB0",
        },
      },
    },
  },
  plugins: [],
};

export default config;
