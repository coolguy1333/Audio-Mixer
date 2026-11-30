// Commit messages are checked against conventional commits (see .github/workflows/pr-title.yml),
// with the same types the PR title check allows.
export default {
  extends: ["@commitlint/config-conventional"],
  rules: {
    "type-enum": [2, "always", ["feat", "fix", "docs", "chore", "refactor", "test", "ci", "perf", "build"]],
  },
};
