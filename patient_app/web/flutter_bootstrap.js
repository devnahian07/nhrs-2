{{flutter_js}}
{{flutter_build_config}}

(function () {
  function hideSplash() {
    var splash = document.getElementById("nhrs-splash");
    if (!splash) return;
    splash.classList.add("is-done");
    window.setTimeout(function () {
      if (splash.parentNode) splash.parentNode.removeChild(splash);
    }, 320);
  }

  _flutter.loader.load({
    onEntrypointLoaded: async function (engineInitializer) {
      var appRunner = await engineInitializer.initializeEngine();
      await appRunner.runApp();
      hideSplash();
    },
  });
})();
