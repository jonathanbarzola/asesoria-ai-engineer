# AsesorIA · research desk

This is a snapshot of the implemented UI, not a proposed brand manual. All entries below come from `src/asesoria/static/chat.css` (selectors noted by group). Model tokenizer configuration is not a visual design source.

## Color

| Property | Value | Role in `src/asesoria/static/chat.css` |
| --- | --- | --- |
| `--ink` | `#000` | Text, masthead and rail |
| `--paper` | `#faf7f3` | Reading surface |
| `--white` | `#fff` | Answers, fields and inverse text |
| `--accent` | `#e93cac` | Mark, masthead rule, primary fill under black text |
| `--accent-ink` | `#861851` | Link, focus and answer note on light backgrounds |
| `--accent-wash` | `#f8e4f0` | Hover and selected feedback |
| `--muted` | `#584e53` | Supporting text and metrics |
| `--rule` | `#ded1d8` | Dividers, reply and suggestion boundaries |
| `--control-edge` | `#8b7b84` | Input and button outlines |

## Type

`src/asesoria/static/chat.css` — `:root` uses `system-ui, sans-serif`, tabular numerals, 100%/1.55. `h1` uses 2.3rem/1.14, tracking −.035em (1.875rem below 46rem); `.wordmark` 1.25rem, weight 750. `.intro` 1.0625rem, labels .9375rem, supporting text .875rem. Body copy is capped at 68ch.

## Space and radius

`src/asesoria/static/chat.css` — `.desk` is capped at 68rem with a 3rem gap and 4rem top space. Below 46rem the columns stack. `.composer` and `.reply` use 1rem padding and .65rem radius, buttons .4rem, fields .35rem. Controls use a minimum 2.75rem height.

## Shadows

`src/asesoria/static/chat.css` — no shadows declared. Surface changes and 1px rules separate the evidence from its surrounding context.

## Motion

`src/asesoria/static/chat.css` — no animation, transitions, easing or stagger. States change immediately, including for reduced motion.

## Components

`src/asesoria/static/chat.css` — a black masthead carries a 3px accent rule. The primary button uses black on pink, secondary controls white. Keyboard focus uses a 3px dark accent outline with a 3px offset. Sources and metrics use rules, not nested panels. Keep labels with values and distinguish zero from missing data.
