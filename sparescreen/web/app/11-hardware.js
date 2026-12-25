  // ---- Hardware ------------------------------------------------------------

  function setName(card, name) { setText(q(card, ".hw-name"), name); }

  function setRing(card, pct) {
    var fill = q(card, ".ring-fill");
    setText(q(card, ".pct"), known(pct) ? Math.round(pct) : "--");
    setStyle(fill, "strokeDashoffset", known(pct) ? RING_LENGTH * (1 - Math.min(pct, 100) / 100) : RING_LENGTH);
    if (known(pct)) setStyle(fill, "stroke", levelColor(pct));
  }

  // Yellow and red relative to where the part starts to throttle, when the PC knows it
  // (the chip's own limit); otherwise the fixed fallbacks given.
  function tempLevels(limit, warn, hot) {
    return known(limit) ? [limit - 15, limit - 5] : [warn, hot];
  }

  // Colors from the Celsius readings; only the number shown follows the unit.
  function setTemp(card, temp, warn, hot) {
    var box = q(card, ".temp");
    setClass(box, known(temp) ? "temp" : "temp na");
    setText(q(box, ".temp-value"), known(temp) ? tempNumber(temp) : "--");
    setText(q(box, ".temp-unit"), tempUnit());
    setStyle(box, "color", !known(temp) ? "" : temp >= hot ? "var(--hot)" : temp >= warn ? "var(--warn)" : "");
  }

  function setExtra(card, watts, fallback) {
    var box = q(card, ".extra");
    var text = known(watts) ? Math.round(watts) + " W" : fallback || "";
    if (box.textContent === text) return;
    box.innerHTML = "";
    if (known(watts)) box.appendChild(icon("bolt"));
    box.appendChild(document.createTextNode(text));
  }

  // Cores in a 2-row grid (12 threads -> 6 per row).
  function renderCores(box, cores) {
    if (box.children.length !== cores.length) {
      box.innerHTML = "";
      var perRow = cores.length <= 8 ? cores.length : Math.ceil(cores.length / 2);
      for (var i = 0; i < cores.length; i++) {
        var core = el("div", "core");
        core.style.width = (100 / perRow) + "%";
        var tile = el("div", "core-box");
        tile.appendChild(el("i"));
        tile.appendChild(el("span"));
        core.appendChild(tile);
        box.appendChild(core);
      }
    }
    for (var j = 0; j < cores.length; j++) {
      var t = box.children[j].firstChild;
      setStyle(t.firstChild, "height", cores[j] + "%");
      setStyle(t.firstChild, "background", cores[j] >= 85 ? "var(--hot)" : cores[j] >= 60 ? "var(--warn)" : "var(--accent)");
      setText(t.lastChild, Math.round(cores[j]));
    }
  }

  function ghz(mhz) { return decimal(mhz / 1000) + " GHz"; }

  function setRows(id, pairs) {
    var items = [];
    for (var i = 0; i < pairs.length; i++) {
      if (known(pairs[i][1]) && pairs[i][1] !== "") items.push([pairs[i][0], pairs[i][1], null, null, pairs[i][2]]);
    }
    fillRows($(id), items, "");
  }

  // Text for a fan, by the original name the system reported ("Fan 2", "GPU"...).
  function fanText(sys, key) {
    var fans = sys.fans || [];
    for (var i = 0; i < fans.length; i++) {
      var f = fans[i];
      if (f.name !== key) continue;
      if (f.gpu) return !f.percent && !f.rpm ? "stopped" : Math.round(f.percent || 0) + "%";
      return Math.round(f.rpm) + " rpm";
    }
    return null;
  }

  // Every card but the main one, which comes first in the list (and alone in sys.gpu).
  // Older agents only send that one.
  function otherGpus(sys) { return (sys.gpus || []).slice(1); }

  // One line per other card, "name ... 12% · 48°C"; past two, the second line sums them up.
  function gpuRows(cards) {
    function line(name, percent, temp) {
      var parts = [];
      if (known(percent)) parts.push(Math.round(percent) + "%");
      if (known(temp)) parts.push(degrees(temp));
      return [name, parts.join(" · ") || "--", "gpu"];
    }
    var first = line(cards[0].name || "GPU 2", cards[0].percent, cards[0].temp);
    if (cards.length < 2) return [first];
    if (cards.length === 2) return [first, line(cards[1].name || "GPU 3", cards[1].percent, cards[1].temp)];
    var top = { percent: null, temp: null };
    cards.slice(1).forEach(function (card) {
      for (var key in top) if (known(card[key])) top[key] = Math.max(top[key] || 0, card[key]);
    });
    return [first, line("+" + (cards.length - 1) + " (highest)", top.percent, top.temp)];
  }

  function renderHardware(sys) {
    if (!sys || sys.error) return;

    var cpu = $("cpu");
    setName(cpu, sys.cpu.name);
    setRing(cpu, sys.cpu.percent);
    var cpuLevels = tempLevels(sys.cpu.temp_limit, 75, 90);
    setTemp(cpu, sys.cpu.temp, cpuLevels[0], cpuLevels[1]);
    setExtra(cpu, sys.cpu.power, sys.cpu.temp === null ? sys.sensors_hint || "no temperature sensor" : "");
    renderCores(q(cpu, ".cores"), sys.cpu.cores);
    setRows("cpu-rows", [
      // average clock / fastest core
      ["Clock", sys.cpu.clock ? decimal(sys.cpu.clock / 1000) + (sys.cpu.clock_max ? " / " + ghz(sys.cpu.clock_max) : " GHz") : null],
      [cfg.cpu_fan ? fanName(cfg.cpu_fan) : "", cfg.cpu_fan ? fanText(sys, cfg.cpu_fan) : null, "fan"]
    ]);

    var gpu = $("gpu");
    var g = sys.gpu;
    setName(gpu, g && g.name);
    if (g) {
      setRing(gpu, g.percent);
      var gpuLevels = tempLevels(g.temp_limit, 75, 85);
      setTemp(gpu, g.temp, gpuLevels[0], gpuLevels[1]);
      setExtra(gpu, g.power);
      if (g.mem_total) {
        var memPct = 100 * g.mem_used / g.mem_total;
        var fill = q(gpu, ".bar-fill");
        setStyle(fill, "width", memPct + "%");
        setStyle(fill, "background", levelColor(memPct));
        setText(q(gpu, ".mem"), "VRAM " + gb(g.mem_used) + " / " + gb(g.mem_total) + " GB");
      }
      var others = otherGpus(sys);
      // There is room for three rows: the other cards take the place of the clocks.
      setRows("gpu-rows", (others.length ? gpuRows(others) : [
        ["Clock", g.clock ? Math.round(g.clock) + " MHz" : null],
        ["Memory", g.mem_clock ? Math.round(g.mem_clock) + " MHz" : null]
      ]).concat([[fanName("GPU"), fanText(sys, "GPU"), "fan"]]));
    } else {
      setRing(gpu, null);
      setTemp(gpu, null);
      setExtra(gpu, null, "GPU not found");
      setRows("gpu-rows", []);
    }

    var ram = $("ram");
    setName(ram, sys.ram.name);
    setRing(ram, sys.ram.percent);
    var mem = q(ram, ".mem");
    setText(mem.firstChild, gb(sys.ram.used));
    setText(mem.lastChild, "/ " + gb(sys.ram.total) + " GB");
    setRows("ram-rows", [
      ["Available", sys.ram.available !== undefined ? size(sys.ram.available) : null],
      ["Swap", sys.ram.swap_total ? Math.round(sys.ram.swap_percent) + "% of " + size(sys.ram.swap_total) : null],
      ["Processes", sys.ram.processes]
    ]);
  }
