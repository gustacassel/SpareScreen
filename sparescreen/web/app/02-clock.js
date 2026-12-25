  // ---- Clock (the phone's own time) ---------------------------------------

  var dateShown = "";

  function tickClock() {
    var now = new Date();
    setClock($("time"), now);
    if (now.toDateString() !== dateShown) {  // formatting it is slow on old phones: once a day
      dateShown = now.toDateString();
      var date = now.toLocaleDateString("en-US", { weekday: "long", day: "numeric", month: "long" });
      $("date").textContent = date.charAt(0).toUpperCase() + date.slice(1);
    }
    updateNight(now);
    updateOffline(now);
  }
