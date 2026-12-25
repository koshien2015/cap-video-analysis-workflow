import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  test: {
    include: ["**/*.test.{ts,tsx}"],
    exclude: ["node_modules", "web/dist"],
    coverage: {
      include: ["server/**", "shared/**", "web/src/**"],
      exclude: ["**/test-data.ts", "**/main.{ts,tsx}", "**/samples/**"],
    },
  },
});
