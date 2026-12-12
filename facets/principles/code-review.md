---
name: code-review
facet: principles
scope: "Code review philosophy, version control practices, collaboration mindset"
does-not-cover: "Language-specific tooling, CI/CD configuration"
metadata:
  version: "1.3.0"
  author: Stacey Vetzal
---

## Workflow & Collaboration

**Version Control:**
- Write descriptive commit messages that explain intent
- Commit small, working changes straight to `main`, or to the integration branch the project names; no feature branches or pull requests
- Pull before you start, and run the project's whole gate before you push
- When CI fails on `main`, fix it before any other work
- Keep each commit to one reason for change
- Put unfinished behavior behind a release toggle that is off in production, and delete the toggle once the behavior stays on

**Code Review Mindset:**
- Review code, not colleagues
- Critique ideas with curiosity: "What if we...", "Have we considered..."
- Assume positive intent
- Psychological safety is paramount
