  // ---- Data from the PC ----------------------------------------------------

  // The agent restarted (an update, quitting and starting again) or, in dev mode, a page
  // file changed: reload so the page matches the agent's code. Its "dev" field changes
  // then (agents before 0.16 only sent it in dev mode).
  var codeVersion = null;
  function checkVersion(version) {
    if (!version) return;
    if (codeVersion === null) codeVersion = version;
    else if (version !== codeVersion) location.reload();
  }

  var latest = null;  // the last reading

  // What each screen shows. Only the one in view is drawn: when it comes into view (show)
  // and on every reading while it stays there.
  var DRAW = {
    hardware: function (d) { renderHardware(d.system); drawHardwareTrend(); },
    ai: function (d) { renderAi(d, d.time); },
    pc: function (d) { renderPc(d.system, d.activity, d.time); renderMedia(d.media); drawNetTrend(); },
    music: function (d) { renderMusic(d.media); },
    game: function (d) { renderGame(d.system, d.activity, d.time); renderFps(d.fps); }
  };  // the photos change on their own (24-photos.js)

  function drawScreen() {
    if (!latest || nightClockOn() || offlineOn) return;  // the night clock and "disconnected" cover it all
    if (DRAW[activeScreen]) DRAW[activeScreen](latest);
  }

  function render(data) {
    latest = data;
    lastData = Date.now();
    var wasAsleep = pcAsleep;
    pcAsleep = !!(data.power && data.power.asleep);
    if (offlineOn || pcAsleep !== wasAsleep) updateOffline(new Date());
    if (!namesTried) {
      namesTried = true;
      tryNames();
    }
    updateInfo = data.update || null;
    checkVersion(data.dev);
    if (data.system && data.system.fans) fanKeys = data.system.fans.map(function (f) { return f.name; });
    onServerConfig(data.config);

    // These go on whatever the screen: alerts, chart points, the top bar.
    checkHeat(data.system);
    watchTools(data);
    recordTrend(data);
    renderPhone(data.phone);

    // Game mode and the music screen change which screens rotate.
    var wasGame = gameOn, wasMusic = musicOn;
    gameOn = !!(cfg.game_mode && data.activity && data.activity.game);
    musicOn = !!(data.media && data.media.playing && data.media.title);
    if (gameOn !== wasGame) {
      show(0);  // entering: the game screen; leaving: back to the first screen
      startRotation();
    } else if (musicOn !== wasMusic) {
      screensChanged();
    }
    watchPhotos(data.photos);
    renderBanner(cfg.banner);
    drawScreen();
  }

  function request(method, url, body, done) {
    var xhr = new XMLHttpRequest();
    xhr.open(method, url);
    xhr.onload = function () {
      var data = {};
      try { data = JSON.parse(xhr.responseText); } catch (e) { /* not JSON */ }
      done(xhr.status, data);
    };
    xhr.onerror = function () { done(0, {}); };
    if (body) xhr.setRequestHeader("Content-Type", "application/json");
    xhr.send(body ? JSON.stringify(body) : null);
  }
