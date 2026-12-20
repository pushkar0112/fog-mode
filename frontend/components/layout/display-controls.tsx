"use client";

import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";

export function DisplayControls() {
  const [light, setLight] = useState(false);
  const [simple, setSimple] = useState(false);
  useEffect(() => {
    function restore() {
      const { dataset } = document.documentElement;
      setLight(dataset.theme === "light");
      setSimple(dataset.mode === "simple");
    }
    restore();
    window.addEventListener("fog-display", restore);
    return () => window.removeEventListener("fog-display", restore);
  }, []);
  function change(key: "mode" | "theme", value: string) {
    document.documentElement.dataset[key] = value;
    try {
      localStorage.setItem("fog-" + key, value);
    } catch {
      /* Session only. */
    }
    window.dispatchEvent(new Event("fog-display"));
  }
  return (
    <div
      className="display-controls"
      role="group"
      aria-label="Display preferences"
    >
      <button
        type="button"
        aria-pressed={simple}
        aria-label="Simple mode"
        title="Toggle simple and advanced views"
        onClick={() => change("mode", simple ? "advanced" : "simple")}
      >
        {simple ? "Simple" : "Advanced"}
      </button>
      <button
        type="button"
        aria-label={light ? "Use midnight theme" : "Use light theme"}
        onClick={() => change("theme", light ? "midnight" : "light")}
      >
        {light ? <Moon size={16} /> : <Sun size={16} />}
      </button>
    </div>
  );
}
