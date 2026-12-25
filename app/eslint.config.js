import js from "@eslint/js";
import hooks from "eslint-plugin-react-hooks";
import ts from "typescript-eslint";

export default ts.config({ ignores: ["web/dist", "coverage"] }, js.configs.recommended, ts.configs.strict, {
  plugins: { "react-hooks": hooks },
  rules: { ...hooks.configs.recommended.rules, "no-console": "error" },
});
