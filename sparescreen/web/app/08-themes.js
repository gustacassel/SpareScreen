  // ---- Themes --------------------------------------------------------------

  var theme = null;

  function applyTheme(name) {
    theme = name || "graphite";  // one the style sheet doesn't know shows the default colors
    document.documentElement.setAttribute("data-theme", theme);
  }

  function nextTheme() {
    var themes = setting("theme");
    if (!themes) return;  // the PC hasn't answered yet
    var next = 0;
    for (var i = 0; i < themes.options.length; i++) {
      if (themes.options[i][0] === theme) next = (i + 1) % themes.options.length;
    }
    saveConfig({ theme: themes.options[next][0] });
    toast("info", themes.label, themes.options[next][1], "palette", 2);
  }
