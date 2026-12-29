import type { Display } from "../display";
import { DEFAULTS, setDisplay, useDisplay } from "../display";
import { Page } from "../ui";

type Options = { [K in keyof Display]: { title: string; help: string; choices: [Display[K], string][] } };

const OPTIONS: Options = {
  theme: { title: "Theme", help: "Light, dark, or whatever this computer uses.", choices: [["system", "Match this computer"], ["light", "Light"], ["dark", "Dark"]] },
  contrast: { title: "Contrast", help: "High contrast uses stronger text and solid outlines.", choices: [["system", "Match this computer"], ["standard", "Standard"], ["high", "High"]] },
  text: { title: "Text size", help: "Everything grows together, so nothing is cut off.", choices: [["100", "Standard"], ["115", "Large"], ["130", "Larger"], ["150", "Largest"]] },
  font: { title: "Typeface", help: "Atkinson Hyperlegible was made by the Braille Institute to keep similar letters apart.", choices: [["standard", "Standard"], ["legible", "Atkinson Hyperlegible"]] },
  colors: { title: "Status colors", help: "Blue and orange stay distinct for most people with color blindness. Every status also has a word or a shape.", choices: [["standard", "Standard"], ["safe", "Blue and orange"]] },
  motion: { title: "Movement", help: "Turns off transitions.", choices: [["system", "Match this computer"], ["off", "None"]] },
};

export function DisplaySettings() {
  const display = useDisplay();
  const changed = (Object.keys(DEFAULTS) as (keyof Display)[]).some((key) => display[key] !== DEFAULTS[key]);
  return (
    <Page
      title="Display settings"
      lead="Changes apply right away and are saved in this browser."
      actions={<button type="button" disabled={!changed} onClick={() => setDisplay(DEFAULTS)}>Reset all</button>}
    >
      <div className="settings">
        {(Object.keys(OPTIONS) as (keyof Display)[]).map((key) => {
          const option = OPTIONS[key];
          return (
            <fieldset key={key} aria-describedby={`${key}-help`}>
              <legend>{option.title}</legend>
              <p id={`${key}-help`} className="muted">{option.help}</p>
              <div className="choices">
                {option.choices.map(([value, label]) => (
                  <label key={value}>
                    <input type="radio" name={key} checked={display[key] === value} onChange={() => setDisplay({ [key]: value })} />
                    {label}
                  </label>
                ))}
              </div>
            </fieldset>
          );
        })}
      </div>
      <section className="block">
        <h2>Preview</h2>
        <ul className="key">
          <li><i className="cell pass" />Passed</li>
          <li><i className="cell mixed" />Passed some attempts</li>
          <li><i className="cell fail" />Wrong</li>
          <li><i className="cell none" />No answer</li>
        </ul>
        <p>Order A-42 holds 10 lamps, 0 of them blue. Il1 and O0 should be easy to tell apart.</p>
      </section>
    </Page>
  );
}
