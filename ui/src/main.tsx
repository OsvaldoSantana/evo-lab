import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App, Banner } from "./App";
import { parseFixtures } from "./data";
import "./styles.css";

function screen() {
  try {
    return <App fixtures={parseFixtures(document.getElementById("evo-data")?.textContent)} />;
  } catch (error) {
    return (
      <>
        <Banner />
        <p role="alert">Não foi possível ler os dados da demonstração: {String(error)}</p>
      </>
    );
  }
}

const root = document.getElementById("root");
if (root) createRoot(root).render(<StrictMode>{screen()}</StrictMode>);
