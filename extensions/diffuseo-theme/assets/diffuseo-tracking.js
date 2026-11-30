/* Diffuséo Ads : bouton J'aime et temps de lecture. Les événements passent par l'API
   Shopify.analytics.publish et sont recueillis par le pixel Diffuséo Ads. */
(function () {
  if (window.__diffuseoTracking) return;
  window.__diffuseoTracking = true;
  var STORAGE = 'diffuseo-likes';

  function publish(name, data) {
    try {
      if (window.Shopify && Shopify.analytics && typeof Shopify.analytics.publish === 'function') {
        Shopify.analytics.publish(name, data);
      }
    } catch (error) { /* le suivi ne doit jamais bloquer la boutique */ }
  }

  function readLikes() {
    try { return JSON.parse(localStorage.getItem(STORAGE) || '{}') || {}; } catch (error) { return {}; }
  }

  function writeLikes(likes) {
    try { localStorage.setItem(STORAGE, JSON.stringify(likes)); } catch (error) { /* navigation privée */ }
  }

  function render(button, liked) {
    button.setAttribute('aria-pressed', liked ? 'true' : 'false');
    var label = button.querySelector('.diffuseo-like__label');
    if (label) label.textContent = liked ? button.dataset.likedLabel : button.dataset.label;
  }

  function setupLikes(root) {
    var likes = readLikes();
    (root || document).querySelectorAll('[data-diffuseo-like]:not([data-ready])').forEach(function (button) {
      button.setAttribute('data-ready', '');
      render(button, !!likes[button.dataset.productId]);
      button.addEventListener('click', function () {
        var current = readLikes();
        var id = button.dataset.productId;
        var liked = !current[id];
        if (liked) current[id] = Date.now(); else delete current[id];
        writeLikes(current);
        render(button, liked);
        publish('diffuseo:like', {productId: id, productTitle: button.dataset.productTitle, liked: liked});
      });
    });
  }

  function setupTime() {
    if (window.DiffuseoAds && window.DiffuseoAds.trackTime === false) return;
    var visibleSince = document.visibilityState === 'visible' ? Date.now() : null;
    var pending = 0;
    function collect() {
      if (visibleSince) { pending += (Date.now() - visibleSince) / 1000; visibleSince = Date.now(); }
    }
    function sendTime() {
      collect();
      var seconds = Math.round(pending);
      if (seconds >= 3) { pending -= seconds; publish('diffuseo:engagement', {seconds: seconds}); }
    }
    setInterval(sendTime, 15000);
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'hidden') { sendTime(); visibleSince = null; }
      else visibleSince = Date.now();
    });
    window.addEventListener('pagehide', sendTime);
  }

  function start() {
    setupLikes(document);
    setupTime();
    // Thèmes qui chargent les fiches produits dynamiquement (aperçu rapide, sections)
    new MutationObserver(function () { setupLikes(document); })
      .observe(document.documentElement, {childList: true, subtree: true});
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
