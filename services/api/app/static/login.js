import { $, logo, send, keep } from "/static/core.js";

document.documentElement.dataset.theme = keep.get("look", "dark");
document.documentElement.dataset.colours = keep.get("colours", "blue");
$("logo").append(logo());
$("form").onsubmit = async (e) => {
  e.preventDefault();
  const b = $("form").querySelector("button"), p = $("problem");
  b.disabled = true; p.hidden = true;
  try { await send("/api/login", { user: $("user").value, password: $("password").value }); location.reload(); } catch (x) { p.textContent = x.message; p.hidden = false; $("password").select(); } finally { b.disabled = false; }
};
