// API docs. Swagger UI is bundled: the Content-Security-Policy blocks scripts from a CDN.
import SwaggerUI from "swagger-ui-dist/swagger-ui-es-bundle.js";
import "swagger-ui-dist/swagger-ui.css";
import "./docs.css";

function savedTheme() {
  try { return window.localStorage.getItem("hr_theme"); } catch { return null; }
}
const dark = savedTheme()
  ? savedTheme() === "dark"
  : !window.matchMedia("(prefers-color-scheme: light)").matches;
document.documentElement.classList.toggle("dark-mode", dark);

SwaggerUI({
  url: "/openapi.json",
  domNode: document.getElementById("docs"),
  validatorUrl: null, // would send the address of this server to swagger.io
  docExpansion: "none",
  defaultModelsExpandDepth: -1,
  displayRequestDuration: true,
  filter: true,
});
