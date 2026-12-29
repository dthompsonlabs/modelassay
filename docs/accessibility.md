# Accessibility

The goal is WCAG 2.2 level AA. No outside audit has been done, so this is a record of what was tested and not a claim of conformance.

## Display settings

| Setting | Choices |
|---|---|
| Theme | Match the computer, light, dark |
| Contrast | Match the computer, standard, high |
| Text size | 100%, 115%, 130%, 150% |
| Typeface | IBM Plex Sans, or Atkinson Hyperlegible from the Braille Institute |
| Status colors | Standard, or blue and orange for color blindness |
| Movement | Match the computer, none |

Settings are saved in your browser and applied before the page appears.

## Built in for everyone

- Every result has a shape or a word as well as a color.
- Everything works by keyboard. In the results grid, the arrow keys move between squares and Enter opens one.
- Each square tells a screen reader the task, the model and the result.
- The time chart has a written summary for each model.

## Tested on every change

- An [axe](https://github.com/dequelabs/axe-core) scan of all seven pages in seven display modes, at desktop and phone sizes.
- No page scrolls sideways, including at the largest text size.
- One full task by keyboard alone, including closing the window and returning to the same square.

## Not tested yet

No one has tested it with a screen reader such as NVDA or VoiceOver, or with people who have disabilities. Automated scans find only some problems. If something gets in your way, please [open an issue](https://github.com/dthompsonlabs/modelassay/issues).
