/**
 * Greetly Embeddable Widget
 * Usage: <script src="https://greetly.io/widget.js" data-business-id="your_id" async></script>
 */
(function () {
  "use strict";

  var script = document.currentScript || (function () {
    var scripts = document.getElementsByTagName("script");
    return scripts[scripts.length - 1];
  })();

  var businessId = script.getAttribute("data-business-id") || "demo_dental";
  var apiUrl = script.getAttribute("data-api-url") || "https://your-backend.onrender.com";
  var primaryColor = script.getAttribute("data-color") || "#2563eb";

  // Inject styles
  var style = document.createElement("style");
  style.textContent = [
    "#iai-container { position:fixed; bottom:20px; right:20px; z-index:9999; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; }",
    "#iai-btn { width:56px; height:56px; border-radius:50%; background:" + primaryColor + "; border:none; cursor:pointer; display:flex; align-items:center; justify-content:center; box-shadow:0 4px 20px rgba(0,0,0,0.15); transition:transform .2s; }",
    "#iai-btn:hover { transform:scale(1.07); }",
    "#iai-panel { display:none; width:340px; height:500px; border-radius:18px; overflow:hidden; box-shadow:0 20px 60px rgba(0,0,0,0.18); margin-bottom:12px; }",
    "#iai-panel iframe { width:100%; height:100%; border:none; }",
  ].join("");
  document.head.appendChild(style);

  // Build container
  var container = document.createElement("div");
  container.id = "iai-container";

  var panel = document.createElement("div");
  panel.id = "iai-panel";

  var iframe = document.createElement("iframe");
  iframe.src = apiUrl + "/widget/" + businessId + "?color=" + encodeURIComponent(primaryColor);
  iframe.title = "AI Assistant";
  iframe.allow = "microphone";
  panel.appendChild(iframe);

  var btn = document.createElement("button");
  btn.id = "iai-btn";
  btn.setAttribute("aria-label", "Open AI chat");
  btn.innerHTML = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>';

  var isOpen = false;
  btn.addEventListener("click", function () {
    isOpen = !isOpen;
    panel.style.display = isOpen ? "block" : "none";
    btn.innerHTML = isOpen
      ? '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2.5" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'
      : '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>';
  });

  container.appendChild(panel);
  container.appendChild(btn);
  document.body.appendChild(container);
})();
