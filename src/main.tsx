// Browser entry point: mount the React application and load the global stylesheet.
import React from "react";
import ReactDOM from "react-dom/client";
import "./styles.css";
import { loadRecordings } from "./data";

const root = ReactDOM.createRoot(document.getElementById("root")!);
root.render(
  <main className="catalog-loading" role="status" aria-live="polite">
    <span className="catalog-loading-mark">JAZZ RECORDING ATLAS</span>
    <p>Loading the recording catalogue…</p>
  </main>,
);

void loadRecordings()
  .then(() => import("./App"))
  .then(({ default: App }) => {
    root.render(<React.StrictMode><App /></React.StrictMode>);
  })
  .catch((error: unknown) => {
    console.error("Unable to load the recording catalogue", error);
    root.render(
      <main className="catalog-loading catalog-load-error" role="alert">
        <span className="catalog-loading-mark">JAZZ RECORDING ATLAS</span>
        <p>The recording catalogue could not be loaded.</p>
        <button onClick={() => window.location.reload()}>Retry loading</button>
      </main>,
    );
  });
