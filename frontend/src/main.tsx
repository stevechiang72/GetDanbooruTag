import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { LanGate } from "./LanGate";

createRoot(document.getElementById("root")!).render(<StrictMode><LanGate /></StrictMode>);
