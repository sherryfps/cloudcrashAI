import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#071018",
        panel: "#101c2c",
        line: "#24384c",
        mist: "#8ea4b8",
        foam: "#e7eef6",
        cyan: "#3dd6f5",
      },
      fontFamily: {
        sans: ['"Segoe UI"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"Cascadia Mono"', "Consolas", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
