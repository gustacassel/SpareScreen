  // ---- Configuration (comes from the PC) -----------------------------------

  // The definitions of the settings, with their defaults, live in the agent (config.py).
  // Until the first data arrives there is nothing to show or to alert about, so the page
  // starts with nothing set: the first screen, without switching, in the default theme.
  var cfg = { screens: [], fan_names: {} };
  var cfgJson = "";
  var schema = null;  // what each setting is and takes: [{key, kind, label, options, note}]
  var fanKeys = [];   // original fan names from the last reading ("Fan 1", "GPU"...)

  function fanName(key) { return (cfg.fan_names && cfg.fan_names[key]) || key; }

  function setting(key) {
    for (var i = 0; schema && i < schema.length; i++) if (schema[i].key === key) return schema[i];
    return null;
  }

  // Asked once, not sent with the data every second: an empty change only gets the answer.
  function loadSchema() {
    if (schema) return;
    request("POST", "config", {}, function (status, data) {
      if (status !== 200 || !data.schema) return;  // asked again when the settings open
      schema = data.schema;
      if (settingsOpen) renderSettings();
    });
  }

  function applyConfig(newCfg) {
    cfg = newCfg;
    applyTheme(params.get("theme") || cfg.theme);
    tickClock();
    show(current);  // draws it again, with the new units
    startRotation();
    if (settingsOpen) renderSettings();
  }

  function onServerConfig(serverCfg) {
    var json = JSON.stringify(serverCfg || null);
    if (!serverCfg || !serverCfg.screens || json === cfgJson) return;
    cfgJson = json;
    applyConfig(serverCfg);
  }

  function saveConfig(changes) {
    var next = {};
    for (var k in cfg) next[k] = cfg[k];
    for (var c in changes) next[c] = changes[c];
    applyConfig(next);
    request("POST", "config", changes, function () {});
  }
