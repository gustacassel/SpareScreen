// The dashboard's script. The files in web/app/ are joined in order into app.js by the
// agent (server.app_js), inside one function, so they share their variables like a single
// file. Deliberately simple JS (no modules or recent syntax) so it runs on old phone browsers.
//
// Preferences (theme, screens, auto-switch, alerts, sound...) are saved on the PC
// and arrive with the data; the gear in the top corner opens the screen to change them.
// What can be set, with its texts, is defined in the agent (config.py).
//
// URL parameters (for testing): ?screen=hardware|ai|pc pins a screen; ?theme=neon forces a theme.
// Gestures: tap = next screen; long press = next theme.

  var RING_LENGTH = 2 * Math.PI * 52;

  function $(id) { return document.getElementById(id); }
  function q(root, sel) { return root.querySelector(sel); }

  function known(value) { return value !== null && value !== undefined; }

  // The page is drawn again every second, but most values are the same as before: these
  // write to the page only when something changed, so an old phone doesn't lay it out again.
  function setText(node, text) {
    text = known(text) ? "" + text : "";
    if (node.textContent !== text) node.textContent = text;
  }

  function setClass(node, name) { if (node.className !== name) node.className = name; }

  // Compared with the last value written, as the browser may read it back in another form.
  function setStyle(node, name, value) {
    var written = node.written || (node.written = {});
    if (written[name] === value) return;
    written[name] = value;
    node.style[name] = value;
  }

  // For blocks built from scratch: puts the new ones in place of the old, except where
  // they came out the same (which also lets their animations run on).
  function setChildren(box, nodes) {
    while (box.children.length > nodes.length) box.removeChild(box.lastChild);
    for (var i = 0; i < nodes.length; i++) {
      var html = nodes[i].outerHTML, old = box.children[i];
      if (old && old.builtFrom === html) continue;
      nodes[i].builtFrom = html;
      if (old) box.replaceChild(nodes[i], old);
      else box.appendChild(nodes[i]);
    }
  }

  function pad(n) { return n < 10 ? "0" + n : "" + n; }

  function levelColor(pct) {
    if (pct >= 85) return "var(--hot)";
    if (pct >= 60) return "var(--warn)";
    return "var(--ok)";
  }

  function decimal(n) { return n.toFixed(1); }
  function gb(bytes) { return decimal(bytes / 1073741824); }

  function size(bytes) {
    if (bytes >= 1099511627776) return decimal(bytes / 1099511627776) + " TB";
    if (bytes >= 1073741824) return decimal(bytes / 1073741824) + " GB";
    return Math.round(bytes / 1048576) + " MB";
  }

  function rate(bytesPerSecond) {
    if (bytesPerSecond >= 1048576) return decimal(bytesPerSecond / 1048576) + " MB/s";
    if (bytesPerSecond >= 1024) return Math.round(bytesPerSecond / 1024) + " KB/s";
    return Math.round(bytesPerSecond) + " B/s";
  }

  // 1234567 -> "1.2M"; 45300 -> "45K"
  function shortNumber(n) {
    if (n >= 1e9) return decimal(n / 1e9) + "B";
    if (n >= 1e6) return decimal(n / 1e6) + "M";
    if (n >= 1e3) return Math.round(n / 1e3) + "K";
    return n + "";
  }

  function duration(seconds) {
    if (seconds < 60) return "less than 1 min";
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    if (h >= 24) return Math.floor(h / 24) + "d " + (h % 24) + "h";
    return h ? h + "h " + pad(m) + "m" : m + " min";
  }

  function ago(seconds) {
    if (seconds < 60) return "now";
    if (seconds < 3600) return Math.floor(seconds / 60) + " min";
    return Math.floor(seconds / 3600) + " h";
  }

  // A time of day as [digits, "AM", "PM" or ""], in the format picked in the settings.
  function clockParts(hours, minutes) {
    if (cfg.clock !== "12h") return [pad(hours) + ":" + pad(minutes), ""];
    return [(hours % 12 || 12) + ":" + pad(minutes), hours < 12 ? "AM" : "PM"];
  }

  function timeText(hours, minutes) {
    var parts = clockParts(hours, minutes);
    return parts[0] + (parts[1] ? " " + parts[1] : "");
  }

  function clockTime(epoch) {
    var d = new Date(epoch * 1000);
    return timeText(d.getHours(), d.getMinutes());
  }

  // The big clocks: <digits><small>PM</small>.
  function setClock(node, date) {
    var parts = clockParts(date.getHours(), date.getMinutes());
    setText(node.firstChild, parts[0]);
    setText(node.lastChild, parts[1]);
  }

  // Temperatures arrive in Celsius, and are compared with their limits in it: only the
  // text follows the unit picked in the settings.
  function tempNumber(celsius) { return Math.round(cfg.temp_unit === "f" ? celsius * 9 / 5 + 32 : celsius); }
  function tempUnit() { return cfg.temp_unit === "f" ? "°F" : "°C"; }
  function degrees(celsius) { return known(celsius) ? tempNumber(celsius) + tempUnit() : ""; }

  function weekdayTime(epoch) {
    var d = new Date(epoch * 1000);
    return d.toLocaleDateString("en-US", { weekday: "short" }).replace(".", "") + ", " + clockTime(epoch);
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  var SVG_NS = "http://www.w3.org/2000/svg";
  function icon(name) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "icon");
    var use = document.createElementNS(SVG_NS, "use");
    use.setAttributeNS("http://www.w3.org/1999/xlink", "xlink:href", "#i-" + name);
    svg.appendChild(use);
    return svg;
  }

  // A "name ........ value" row, with an optional small bar (0-100) below. The parts that
  // change are kept in the element, for updateRow.
  function row(name, value, barPct, barColor, iconName) {
    var li = el("li");
    var line = el("div", "row-line");
    var label = el("span", "row-name");
    if (iconName) label.appendChild(icon(iconName));
    var nameText = document.createTextNode(name);
    label.appendChild(nameText);
    line.appendChild(label);
    var valueBox = el("span", "row-value", value);
    line.appendChild(valueBox);
    li.appendChild(line);
    var fill = null;
    if (known(barPct)) {
      var bar = el("div", "bar");
      fill = el("div", "bar-fill");
      setStyle(fill, "transition", "none");
      setRowBar(fill, barPct, barColor);
      bar.appendChild(fill);
      li.appendChild(bar);
    }
    li.parts = { name: nameText, value: valueBox, fill: fill, icon: iconName || "" };
    return li;
  }

  function setRowBar(fill, pct, color) {
    setStyle(fill, "width", Math.min(pct, 100) + "%");
    setStyle(fill, "background", color || "var(--accent)");
  }

  // The same row with new values; false if it has another shape (icon, bar) and needs building.
  function updateRow(li, item) {
    var p = li.parts;
    if (!p || p.icon !== (item[4] || "") || !!p.fill !== known(item[2])) return false;
    setText(p.name, item[0]);
    setText(p.value, item[1]);
    if (p.fill) setRowBar(p.fill, item[2], item[3]);
    return true;
  }

  // Fills a list with rows, each [name, value, barPct, barColor, iconName], reusing the
  // ones already there.
  function fillRows(list, items, emptyText) {
    if (!items.length) {
      if (list.children.length !== 1 || list.firstChild.parts || list.textContent !== emptyText) {
        list.innerHTML = "";
        if (emptyText) list.appendChild(el("li", "empty", emptyText));
      }
      return;
    }
    while (list.children.length > items.length) list.removeChild(list.lastChild);
    for (var i = 0; i < items.length; i++) {
      var li = list.children[i];
      if (li && updateRow(li, items[i])) continue;
      var fresh = row.apply(null, items[i]);
      if (li) list.replaceChild(fresh, li);
      else list.appendChild(fresh);
    }
  }

  var params = new URLSearchParams(location.search);
