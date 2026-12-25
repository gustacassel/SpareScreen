  // ---- Settings (panel) ----------------------------------------------------

  var settingsOpen = false;
  var updateInfo = null;  // {"version", "latest"} from the PC (data.update)

  function chip(label, on, onTap, swatch) {
    var b = el("button", "chip" + (on ? " on" : ""));
    if (swatch) {
      var dot = el("span", "swatch");
      dot.style.background = swatch[0];
      dot.style.borderColor = swatch[1];
      b.appendChild(dot);
    }
    b.appendChild(document.createTextNode(label));
    b.addEventListener("click", onTap);
    return b;
  }

  function fillChips(box, chips) {
    box.innerHTML = "";
    for (var i = 0; i < chips.length; i++) box.appendChild(chips[i]);
  }

  function save(key, value) {
    var changes = {};
    changes[key] = value;
    saveConfig(changes);
  }

  // One control per kind of setting (see Setting in the agent's config.py).
  var CONTROLS = {
    choice: function (box, s) {
      fillChips(box, s.options.map(function (opt) {
        return chip(opt[1], cfg[s.key] === opt[0], function () {
          save(s.key, opt[0]);
          if (AFTER_CHANGE[s.key]) AFTER_CHANGE[s.key](opt[0]);
        }, opt[2] ? [opt[2], opt[3]] : null);
      }));
    },
    list: function (box, s) {
      fillChips(box, s.options.map(function (opt) {
        var on = cfg[s.key].indexOf(opt[0]) >= 0;
        return chip(opt[1], on, function () {
          var list = cfg[s.key].filter(function (v) { return v !== opt[0]; });
          if (!on) list.push(opt[0]);
          if (list.length) save(s.key, list);  // at least one
        });
      }));
    },
    hours: renderHours,
    fan: function (box, s) {
      var fans = fanKeys.filter(function (k) { return k !== "GPU"; });
      fillChips(box, [null].concat(fans).map(function (key) {
        return chip(key === null ? "None" : fanName(key), cfg[s.key] === key, function () { save(s.key, key); });
      }));
    },
    fan_names: renderFanFields
  };

  var AFTER_CHANGE = {
    sound: function (on) { if (on) { unlockAudio(); chime(); } },  // sound sample
    burn_in: function () { shiftContent(); }
  };

  var settingRows = {};  // key -> {box, note}, built once the definitions arrive

  function buildSettings() {
    $("set-rows").innerHTML = "";
    schema.forEach(function (s) {
      if (!CONTROLS[s.kind]) return;
      var line = el("div", "set-row");
      var label = el("span", "set-label", s.label);
      var note = el("small", "", s.note);
      label.appendChild(note);
      line.appendChild(label);
      var box = el("div", "chips");
      line.appendChild(box);
      $("set-rows").appendChild(line);
      settingRows[s.key] = { box: box, note: note };
    });
  }

  function renderSettings() {
    if (!schema) return;  // still "Loading..."
    if (!$("set-rows").querySelector(".set-row")) buildSettings();
    schema.forEach(function (s) {
      if (settingRows[s.key]) CONTROLS[s.kind](settingRows[s.key].box, s);
    });
    if (settingRows.update_check) {
      setText(settingRows.update_check.note, !updateInfo ? "" : updateInfo.latest
        ? updateInfo.latest + " is out: update from the PC window"
        : "you have " + updateInfo.version);
    }
  }

  // Start and end hour. The browser's own list: any phone has a good one, however small.
  function renderHours(box, s) {
    if (box.contains(document.activeElement)) return;  // its list is open
    box.innerHTML = "";
    nightHours().forEach(function (value, i, hours) {
      var field = el("label", "hour-field");
      field.appendChild(el("span", "", i ? "to" : "from"));
      var select = el("select");
      for (var h = 0; h < 24; h++) {
        var option = el("option", "", timeText(h, 0));
        option.value = h;
        select.appendChild(option);
      }
      select.value = value;
      select.addEventListener("change", function () {
        hours[i] = Number(select.value);
        select.blur();
        save(s.key, hours.join("-"));
      });
      field.appendChild(select);
      box.appendChild(field);
    });
  }

  // One field per fan. Does not redraw while someone is typing.
  function renderFanFields(box) {
    if (box.contains(document.activeElement)) return;
    box.innerHTML = "";
    if (!fanKeys.length) box.appendChild(el("span", "detail", "no fans found"));
    fanKeys.forEach(function (key) {
      var field = el("label", "fan-field", key);
      var input = el("input");
      input.type = "text";
      input.maxLength = 16;
      input.placeholder = key;
      input.value = (cfg.fan_names && cfg.fan_names[key]) || "";
      input.addEventListener("change", function () {
        var names = {};
        for (var k in cfg.fan_names) names[k] = cfg.fan_names[k];
        if (input.value.trim()) names[key] = input.value.trim();
        else delete names[key];
        saveConfig({ fan_names: names });
      });
      input.addEventListener("keydown", function (e) { if (e.keyCode === 13) input.blur(); });  // Enter saves
      field.appendChild(input);
      box.appendChild(field);
    });
  }

  function openSettings() {
    settingsOpen = true;
    stopRotation();
    loadSchema();
    renderSettings();
    $("settings").className = "settings open";
    renderConnect();
  }

  // "Connect a phone": address and pairing code, only when this page runs on the PC itself
  // (the agent answers /info to this machine only).
  function renderConnect() {
    var box = $("set-connect");
    box.innerHTML = "";
    request("GET", "info", null, function (status, info) {
      if (status !== 200) return;
      var lines = [];
      if (info.phone_url) lines.push(["Phone address", info.phone_url]);
      lines.push(["Pairing code", "in the SpareScreen window"]);  // not sent here: a USB phone is "this PC" too
      lines.push(["USB", "plug the phone in with USB debugging on"]);
      for (var i = 0; i < lines.length; i++) {
        var row = el("div", "connect-row");
        row.appendChild(el("span", "connect-label", lines[i][0]));
        row.appendChild(el("b", "", lines[i][1]));
        box.appendChild(row);
      }
      if (info.version) box.appendChild(el("div", "detail small", "SpareScreen " + info.version));
    });
  }

  function closeSettings() {
    settingsOpen = false;
    $("settings").className = "settings";
    startRotation();
  }

  $("gear").addEventListener("click", function (e) { e.stopPropagation(); openSettings(); });
  $("set-close").addEventListener("click", function (e) { e.stopPropagation(); closeSettings(); });
  $("settings").addEventListener("click", function (e) {
    e.stopPropagation();
    if (e.target === $("settings")) closeSettings();  // tapping outside the panel closes it
  });
