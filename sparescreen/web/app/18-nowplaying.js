  // ---- Now playing (PC screen) ------------------------------------------------

  function minutes(seconds) {
    var s = Math.max(0, Math.round(seconds));
    return Math.floor(s / 60) + ":" + pad(s % 60);
  }

  function renderMedia(media) {
    var block = $("media-block");
    // Hidden while the music screen is on: it shows the same, bigger.
    if (cfg.screens.indexOf("music") >= 0 || !media || !media.available || !media.playing || !media.title) {
      setStyle(block, "display", "none");
      return;
    }
    setStyle(block, "display", "");
    setClass(block, "now-block" + (media.status === "paused" ? " paused" : ""));
    setText($("media-title"), media.title);
    var meta = [];
    if (media.artist) meta.push(media.artist);
    if (media.app) meta.push(media.app);
    if (media.status === "paused") meta.push("paused");
    var hasTime = known(media.position) && media.duration;
    if (hasTime) meta.push(minutes(media.position) + " / " + minutes(media.duration));
    setText($("media-meta"), meta.join(" · "));
    var fill = $("media-bar");
    setStyle(fill, "transition", "none");
    setStyle(fill, "width", hasTime ? Math.min(100, 100 * media.position / media.duration) + "%" : "0");
    setStyle(fill.parentNode, "display", hasTime ? "" : "none");
  }

  // In the top bar, on every screen. "" hides it.
  function setBattery(text, level) {
    var box = $("phone-batt");
    setStyle(box, "display", text ? "inline" : "none");
    setClass(box, "phone-batt" + level);
    if (box.textContent === text) return;
    box.innerHTML = "";
    box.appendChild(icon("battery"));
    box.appendChild(document.createTextNode(text));
  }

  function renderPhone(phone) {
    var devices = phone && phone.devices ? phone.devices : [];
    var d = null;  // the hottest phone, if several are plugged in
    for (var i = 0; i < devices.length; i++) {
      if (!d || (devices[i].temp || 0) > (d.temp || 0)) d = devices[i];
    }
    if (!d) {
      setBattery(browserBattery ? Math.round(browserBattery.level * 100) + "%" : "", "");
      return;
    }
    var hot = (known(d.temp) && d.temp >= BATTERY_HOT) || d.health === "overheat";
    setBattery((known(d.level) ? d.level + "%" : "--") + (known(d.temp) ? " · " + degrees(d.temp) : ""),
               hot ? " hot" : known(d.temp) && d.temp >= BATTERY_WARM ? " warm" : "");
    if (hot && !batteryAlerted) {
      batteryAlerted = true;
      chime();
      toast("attention", "Phone battery is hot",
            (known(d.temp) ? degrees(d.temp) + " · " : "") + "unplug it or give it more air", "alert", 15);
    } else if (!hot && known(d.temp) && d.temp < BATTERY_RESET) {
      batteryAlerted = false;
    }
  }
