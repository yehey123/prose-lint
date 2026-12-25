# prose-lint

Zero-dependency Python (>=3.11) prose and Markdown linter.

## Rules

- `PRS001`: Chatbot artifacts (e.g. `` `Certainly!` ``, `` `I hope this helps` ``) in prose spans.
- `PRS002`: Curly/smart quotes outside code spans.
- `PRS003`: Decorative emojis inside Markdown ATX headings.
- `PRS004`: Bold-label echo bullets (e.g. `- **Performance:** Performance improved...`).

## Usage

```bash
prose-lint check [paths...] [--root PATH] [--diff REF] [--format text|json|github]
prose-lint fix [paths...] [--root PATH] [--dry-run]
prose-lint hook --target auto|claude|agy
```
