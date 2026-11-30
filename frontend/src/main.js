/**
 * main.js — browser entry point. Loads global styles and starts the
 * Svelte app inside <div id="app"> in index.html.
 */

import { mount } from "svelte";
import "./app.css";
import App from "./App.svelte";

const app = mount(App, {
  target: document.getElementById("app"),
});

export default app;
