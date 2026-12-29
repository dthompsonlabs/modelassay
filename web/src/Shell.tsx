import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { isDark, setDisplay, useDisplay } from "./display";

const LINKS = [
  { to: "/", label: "Results", end: true },
  { to: "/runs", label: "Runs", end: false },
  { to: "/routing", label: "Routing", end: false },
  { to: "/tests", label: "Test sets", end: false },
  { to: "/models", label: "Models", end: false },
];

function ThemeButton() {
  const next = isDark(useDisplay()) ? "light" : "dark";
  return <button type="button" className="quiet" onClick={() => setDisplay({ theme: next })}>Use {next} theme</button>;
}

export function Shell() {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const main = useRef<HTMLElement>(null);
  const previous = useRef(pathname);

  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    setOpen(false);
    window.scrollTo(0, 0);
    main.current?.focus({ preventScroll: true });
  }, [pathname]);

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="side">
        <div className="side-top">
          <NavLink to="/" className="brand" aria-label="ModelAssay, results">
            <svg viewBox="0 0 32 32" aria-hidden="true">
              <path className="brand-mark" d="M9 1h14l8 8v14l-8 8H9l-8-8V9z" />
              <path className="brand-line" d="M8 22V10l8 8 8-8v12" />
            </svg>
            ModelAssay
          </NavLink>
          <button type="button" className="menu" aria-expanded={open} aria-controls="nav" onClick={() => setOpen(!open)}>
            Menu
          </button>
        </div>
        <div id="nav" className={open ? "side-body open" : "side-body"}>
          <nav aria-label="Main">
            {LINKS.map((link) => (
              <NavLink key={link.to} to={link.to} end={link.end}>{link.label}</NavLink>
            ))}
          </nav>
          <footer>
            <ThemeButton />
            <NavLink to="/display">Display settings</NavLink>
            <p>
              Built by <a href="https://github.com/dthompsonlabs" target="_blank" rel="noreferrer">David Thompson</a>
            </p>
          </footer>
        </div>
      </header>
      <main id="main" ref={main} tabIndex={-1}><Outlet /></main>
    </div>
  );
}
