  // ---- PC: what is going on ------------------------------------------------

  function renderPc(sys, act, now) {
    if (act && !act.error) {
      var game = act.game;
      // With game mode on the game has its own screen, so the block would only repeat it.
      setStyle($("game-block"), "display", cfg.game_mode ? "none" : "");
      setText($("game-name"), game ? game.name : "No game running");
      setClass($("game-name"), "now-name" + (game ? "" : " none"));
      setText($("game-meta"), game
        ? "running for " + duration(now - game.since) + " · CPU " + Math.round(game.cpu) + "% · " + size(game.mem)
        : "");
      var focus = act.focus;
      // While playing, the app in focus is usually the game itself: skip the repeat to make room.
      setStyle($("focus-block"), "display", game && focus && focus.name === game.name ? "none" : "");
      setText($("focus-name"), focus ? focus.name : "--");
      setText($("focus-meta"), focus ? "CPU " + Math.round(focus.cpu) + "% · " + size(focus.mem) : "");
      fillRows($("top-list"), act.top.map(function (p) {
        return [p.name, Math.round(p.cpu) + "% · " + size(p.mem)];
      }), "--");
    }
    if (!sys || sys.error) return;

    var fans = sys.fans || [];
    fillRows($("fan-list"), fans.map(function (f) {
      if (f.gpu) {
        var stopped = !f.percent && !f.rpm;
        return [fanName(f.name), stopped ? "stopped" : Math.round(f.percent || 0) + "%" + (f.rpm ? " · " + Math.round(f.rpm) + " rpm" : ""),
                f.percent || 0];
      }
      // No % on the motherboard: the bar is the speed relative to 3000 rpm.
      return [fanName(f.name), Math.round(f.rpm) + " rpm", f.percent !== null ? f.percent : f.rpm / 30];
    }), "no sensors (open LibreHardwareMonitor)");

    if (sys.net) {
      setText($("net-down"), rate(sys.net.down));
      setText($("net-up"), rate(sys.net.up));
    }
    setText($("uptime"), sys.uptime ? "PC up for " + duration(sys.uptime) : "");

    var drives = sys.drives || [];
    var temps = drives.filter(function (d) { return known(d.temp); })
      .map(function (d) { return tempNumber(d.temp) + "°"; }).join(" · ");
    var rows = (sys.disks || []).map(function (d) {
      var color = d.percent >= 95 ? "var(--hot)" : d.percent >= 85 ? "var(--warn)" : "var(--accent)";
      return [d.name, size(d.free) + " free", d.percent, color];
    });
    if (temps) rows.push(["Temp.", temps]);
    fillRows($("disk-list"), rows, "--");
  }
