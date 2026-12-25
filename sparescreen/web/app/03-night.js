  // ---- Burn-in protection and night mode -----------------------------------
  // A dashboard shows the same things in the same place for hours, which can burn
  // into OLED screens. Every minute the whole page moves a few pixels (invisible to
  // the eye), and at night it can dim or show only a clock that wanders around.

  var nightOn = false;
  var nightWakeUntil = 0;  // a tap at night shows the dashboard for a while

  function shiftContent() {
    var x = cfg.burn_in ? Math.round(Math.random() * 6 - 3) : 0;
    var y = cfg.burn_in ? Math.round(Math.random() * 6 - 3) : 0;
    var t = "translate(" + x + "px," + y + "px)";
    document.body.style.webkitTransform = t;
    document.body.style.transform = t;
  }
  setInterval(shiftContent, 60000);

  // "23-7": from 23:00 to 6:59; the same hour twice is the whole day (as in screen.py).
  function isNightTime(now) {
    var hours = nightHours();
    var start = hours[0], end = hours[1], h = now.getHours();
    return start < end ? (h >= start && h < end) : (h >= start || h < end);
  }

  function nightHours() {
    var parts = (cfg.night_hours || "23-7").split("-");
    return [Number(parts[0]), Number(parts[1])];
  }

  // Anywhere it fits whole: how much room there is depends on the screen and the format.
  function moveNightClock() {
    var t = $("night-time"), box = $("night-clock");
    t.style.left = Math.round(Math.random() * Math.max(0, box.offsetWidth - t.offsetWidth)) + "px";
    t.style.top = Math.round(Math.random() * Math.max(0, box.offsetHeight - t.offsetHeight)) + "px";
  }

  function nightClockOn() { return nightOn && cfg.night_mode === "clock"; }

  function updateNight(now) {
    var clockWas = nightClockOn();
    nightOn = (cfg.night_mode === "dim" || cfg.night_mode === "clock") && isNightTime(now) &&
              Date.now() > nightWakeUntil;
    setClass($("night-dim"), "night-dim" + (nightOn && cfg.night_mode === "dim" ? " on" : ""));
    var clock = nightClockOn();
    setClass($("night-clock"), "night-clock" + (clock ? " on" : ""));
    if (clock) {
      setClock($("night-time"), now);
      if (!clockWas || now.getSeconds() === 0) moveNightClock();
    } else if (clockWas) {
      drawScreen();  // not kept up to date while the clock covered it
    }
  }
