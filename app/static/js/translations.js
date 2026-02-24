/* translations.js — i18n dictionary + t() helper
   Must be loaded BEFORE upload.js and gallery.js (see base.html) */

(function () {
  var TRANSLATIONS = {
    fr: {
      // Upload — dynamic UI
      'upload.btn_label':      function(n) { return 'Uploader ' + n + ' fichier' + (n > 1 ? 's' : ''); },
      'upload.in_progress':    'Upload en cours\u2026',
      'upload.error_prefix':   'Erreur\u00a0: ',
      'upload.network_error':  'Erreur r\u00e9seau',
      'upload.remove_title':   'Retirer',
      'upload.copy':           'Copier',
      'upload.copied':         '\u2713\u00a0Copi\u00e9\u00a0!',

      // Slot counter
      'slots.available':       function(n) { return n + ' emplacement' + (n > 1 ? 's' : '') + ' disponible' + (n > 1 ? 's' : ''); },
      'slots.limit':           'Limite atteinte (10/10)',
      'slots.default':         '10 emplacements disponibles',

      // Upload toasts
      'toast.uploaded':        function(n) { return n + ' image' + (n > 1 ? 's' : '') + ' upload\u00e9e' + (n > 1 ? 's' : ''); },

      // Gallery — loading / empty states
      'gallery.loading':       'Chargement\u2026',
      'gallery.server_error':  'Erreur serveur',
      'gallery.error_prefix':  'Erreur\u00a0: ',
      'gallery.count':         function(n) { return n + ' image' + (n > 1 ? 's' : ''); },
      'gallery.no_results_h3': 'Aucun r\u00e9sultat',
      'gallery.no_results_p':  'Essayez d\u2019\u00e9largir votre recherche ou de r\u00e9initialiser les filtres.',
      'gallery.reset_filters': 'R\u00e9initialiser les filtres',
      'gallery.empty_h3':      'Aucune image pour l\u2019instant',
      'gallery.empty_p':       'Commencez par uploader vos premi\u00e8res images.',
      'gallery.upload_cta':    'Uploader',
      'gallery.no_tags':       'Aucun tag',

      // Modal — URLs
      'modal.webp_label':      'WebP\u00a0\u00b7 optimis\u00e9 CDN',
      'modal.thumb_label':     'Miniature JPEG',
      'modal.copy':            'Copier',
      'modal.copied':          '\u2713\u00a0Copi\u00e9',

      // Modal — inline edits
      'modal.name_saved':       'Nom modifi\u00e9',
      'modal.collection_saved': 'Collection modifi\u00e9e',
      'modal.tags_saved':       'Tags enregistr\u00e9s',
      'modal.saving':           '\u2026',
      'modal.save_btn':         'Enregistrer',
      'modal.error_prefix':     'Erreur\u00a0: ',
      'modal.delete_confirm':   'Supprimer cette image d\u00e9finitivement\u00a0?',
      'modal.delete_toast':     'Image supprim\u00e9e',
      'modal.delete_error':     'Erreur suppression\u00a0: ',
      'modal.network_error':    'Erreur r\u00e9seau\u00a0: ',
    },

    en: {
      // Upload — dynamic UI
      'upload.btn_label':      function(n) { return 'Upload ' + n + ' file' + (n > 1 ? 's' : ''); },
      'upload.in_progress':    'Uploading\u2026',
      'upload.error_prefix':   'Error: ',
      'upload.network_error':  'Network error',
      'upload.remove_title':   'Remove',
      'upload.copy':           'Copy',
      'upload.copied':         '\u2713\u00a0Copied!',

      // Slot counter
      'slots.available':       function(n) { return n + ' slot' + (n > 1 ? 's' : '') + ' available'; },
      'slots.limit':           'Limit reached (10/10)',
      'slots.default':         '10 slots available',

      // Upload toasts
      'toast.uploaded':        function(n) { return n + ' image' + (n > 1 ? 's' : '') + ' uploaded'; },

      // Gallery — loading / empty states
      'gallery.loading':       'Loading\u2026',
      'gallery.server_error':  'Server error',
      'gallery.error_prefix':  'Error: ',
      'gallery.count':         function(n) { return n + ' image' + (n > 1 ? 's' : ''); },
      'gallery.no_results_h3': 'No results',
      'gallery.no_results_p':  'Try broadening your search or resetting the filters.',
      'gallery.reset_filters': 'Reset filters',
      'gallery.empty_h3':      'No images yet',
      'gallery.empty_p':       'Start by uploading your first images.',
      'gallery.upload_cta':    'Upload',
      'gallery.no_tags':       'No tags',

      // Modal — URLs
      'modal.webp_label':      'WebP\u00a0\u00b7 CDN optimised',
      'modal.thumb_label':     'JPEG thumbnail',
      'modal.copy':            'Copy',
      'modal.copied':          '\u2713\u00a0Copied',

      // Modal — inline edits
      'modal.name_saved':       'Name updated',
      'modal.collection_saved': 'Collection updated',
      'modal.tags_saved':       'Tags saved',
      'modal.saving':           '\u2026',
      'modal.save_btn':         'Save',
      'modal.error_prefix':     'Error: ',
      'modal.delete_confirm':   'Permanently delete this image?',
      'modal.delete_toast':     'Image deleted',
      'modal.delete_error':     'Delete error: ',
      'modal.network_error':    'Network error: ',
    }
  };

  function getCookie(name) {
    var match = document.cookie.match('(?:^|;)\\s*' + name + '=([^;]*)');
    return match ? decodeURIComponent(match[1]) : null;
  }

  var lang = getCookie('lang') === 'en' ? 'en' : 'fr';
  window.LANG = lang;

  var dict = TRANSLATIONS[lang];

  window.t = function (key, arg) {
    var entry = dict[key];
    if (entry === undefined) {
      return key;
    }
    return typeof entry === 'function' ? entry(arg) : entry;
  };
})();
