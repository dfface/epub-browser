// 禁用浏览器自动恢复滚动位置（连续滚动模式自己管理位置）
if ('scrollRestoration' in history) {
    history.scrollRestoration = 'manual';
}

function isFontAvailable(fontName) {
    var canvas = document.createElement('canvas');
    var context = canvas.getContext('2d');
    
    var baseText = 'abcdefghijklmnopqrstuvwxyz0123456789';
    context.font = '72px sans-serif';
    var baselineWidth = context.measureText(baseText).width;
    
    context.font = '72px ' + fontName + ', sans-serif';
    var testWidth = context.measureText(baseText).width;
    
    return testWidth !== baselineWidth;
}

var commonFonts = [
    'Arial', 'Helvetica', 'Times New Roman', 'Helvetica',
    'Courier New','Trebuchet MS', 'Arial Black','Segoe UI', 'Microsoft YaHei', "微软雅黑", 'SimSun',
    'SimHei',"Heiti", "Song Ti", "Kai Ti", 'KaiTi', 'FangSong', "Fang Song", "宋体", "仿宋", "黑体",
    'STHeiti', 'STKaiti', 'STSong', 'STFangsong', 'PingFang SC', 'Heiti SC', 
    'Noto Sans SC', 'WenQuanYi Micro Hei', 'MiSans', 'Alimama ShuHeiTi',
    'LXGW WenKai', 'Amazon Ember',
];

function getAvailableFonts() {
    return commonFonts.filter(function(font) {
        return isFontAvailable(font);
    });
}

function updateFontFamily(fontFamily, fontFamilyInput) {
    var fontFamilySelect = document.getElementById('fontFamilySelect');
    var customFontInput = document.getElementById('customFontInput');
    var customFontFamily = document.getElementById('customFontFamily');
    fontFamilySelect.value = fontFamily;
    
    // 获取 EPUB 内容容器
    var ebContent = document.querySelector('[data-eb-styles]');
    
    if (fontFamily === "ebook-default") {
        // 使用电子书内置字体 - 移除字体覆盖样式
        document.documentElement.style.setProperty('--font-family', '');
        document.body.style.fontFamily = '';
        if (ebContent) {
            ebContent.classList.add('ebook-font-default');
        }
    } else {
        // 使用用户选择的字体 - 添加字体覆盖样式
        var targetFontFamily = fontFamily === "custom" ? fontFamilyInput : fontFamily;
        document.documentElement.style.setProperty('--font-family', targetFontFamily);
        document.body.style.fontFamily = targetFontFamily;
        if (ebContent) {
            ebContent.classList.remove('ebook-font-default');
        }
    }
    
    if (fontFamily == "custom") {
        customFontInput.style.display = 'flex';
        customFontFamily.value = fontFamilyInput;
    } else {
        customFontInput.style.display = 'none';
    }
    if (fontFamily == "custom") {
        localStorage.setItem('font_family_input', fontFamilyInput);
        localStorage.setItem('font_family', "custom");
        if (!window.epubBrowserCache) {
            window.epubBrowserCache = {};
        }
        window.epubBrowserCache.font_family_input = fontFamilyInput;
        window.epubBrowserCache.font_family = "custom";
    } else {
        localStorage.setItem('font_family', fontFamily);
        if (!window.epubBrowserCache) {
            window.epubBrowserCache = {};
        }
        window.epubBrowserCache.font_family = fontFamily;
    }
    document.dispatchEvent(new CustomEvent('epub:reader-typography-change'));
}

function showNotification(message, type) {
    return window.EpubBrowserNotification.show(message, type);
}

function getElementHeight(element) {
    var content = document.getElementById('eb-content');
    var tempElement = element.cloneNode(true);
    tempElement.style.visibility = 'hidden';
    tempElement.style.position = 'absolute';
    content.appendChild(tempElement);
    
    var height = tempElement.getBoundingClientRect().height;
    var styles = window.getComputedStyle(element);
    var marginTop = parseFloat(styles.marginTop) || 0;
    var marginBottom = parseFloat(styles.marginBottom) || 0;
    
    content.removeChild(tempElement);
    
    return height + marginTop + marginBottom;
}

function scopeCSS(cssText, scopeSelector) {
  if (!scopeSelector) scopeSelector = '[data-eb-styles]';
  var keyframesMap = {};
  var keyframeCounter = 0;
  
  var processedKeyframes = cssText.replace(
    /(@keyframes\s+)([\w-]+)(\s*\{[\s\S]*?\})/g,
    function(match, prefix, name, content) {
      var scopedName = 'eb-' + keyframeCounter++ + '-' + name;
      keyframesMap[name] = scopedName;
      return prefix + scopedName + content;
    }
  );
  
  function matchingBrace(css, openIndex) {
    var depth = 0;
    for (var k = openIndex; k < css.length; k++) {
      if (css[k] === '{') { depth++; }
      else if (css[k] === '}') {
        depth--;
        if (depth === 0) { return k; }
      }
    }
    return css.length;
  }

  function scopeSelectorList(prelude, scope) {
    var parts = prelude.split(',');
    var scoped = [];
    for (var i = 0; i < parts.length; i++) {
      scoped.push(scopeComplexSelector(parts[i].trim(), scope));
    }
    return scoped.join(', ');
  }

  // Brace-aware scoping: walk top-level rules and recurse into grouping at-rules
  // (@media/@supports/@scope/@container). This correctly handles nested blocks
  // such as "@media (prefers-color-scheme: dark) { :root { ... } }", which the
  // previous flat regex mis-parsed and left unscoped.
  function scopeRules(css, scope) {
    var out = '';
    var i = 0;
    while (i < css.length) {
      var at = css.indexOf('{', i);
      if (at === -1) { out += css.slice(i); break; }
      var prelude = css.slice(i, at);
      var j = matchingBrace(css, at);
      var block = css.slice(at + 1, j);
      if (/^\s*@/.test(prelude)) {
        var m = prelude.match(/^\s*@([\w-]+)/);
        var name = m ? m[1].toLowerCase() : '';
        if (name === 'media' || name === 'supports' || name === 'scope' || name === 'container') {
          out += prelude + '{' + scopeRules(block, scope) + '}';
        } else {
          out += prelude + '{' + block + '}';
        }
      } else {
        out += scopeSelectorList(prelude, scope) + '{' + block + '}';
      }
      i = j + 1;
    }
    return out;
  }
  
  var scopeComplexSelector = function(selector, scope) {
    if (selector.indexOf(scope) !== -1) return selector;
    // Book "root" selectors (:root / :host / html / body) must be scoped to the
    // content container itself, never the document root. Otherwise the book's
    // custom properties (e.g. --accent, --border, --code-bg) leak onto <html>
    // and override the app's own :root variables, or fail to apply at all.
    if (selector === ':root' || selector === ':host' || selector === 'html' || selector === 'body') return scope;
    if (selector.indexOf(':not(') !== -1 || selector.indexOf(':is(') !== -1 || selector.indexOf(':where(') !== -1) {
      return selector.replace(/(:not\(|:is\(|:where\()([^)]+)\)/g, function(m, p, inner) {
        var scopedInner = inner.split(',').map(function(s) {
          return scopeComplexSelector(s.trim(), scope);
        }).join(', ');
        return p + scopedInner + ')';
      });
    }
    var pseudoMatch = selector.match(/(.*?)(::?[a-zA-Z-]+(?:\([^)]+\))?)$/);
    if (pseudoMatch) {
      var base = pseudoMatch[1].trim();
      var pseudo = pseudoMatch[2];
      if (base === '') return scope + pseudo;
      return scope + ' ' + base + pseudo;
    }
    return scope + ' ' + selector;
  };
  
  var result = scopeRules(processedKeyframes, scopeSelector);
  for (var orig in keyframesMap) {
    if (keyframesMap.hasOwnProperty(orig)) {
      var reg = new RegExp('\\b' + orig + '\\b', 'g');
      result = result.replace(reg, keyframesMap[orig]);
    }
  }

  // Books key their dark palette off the OS via @media (prefers-color-scheme:
  // dark). The reader switches themes with a class on <html> (.dark-mode for
  // dark, plus sepia/forest/ocean variants), NOT via the OS setting. So we
  // CONVERT each such block into a .dark-mode [data-eb-styles] block and DROP
  // the original @media wrapper. This makes the book's dark palette follow the
  // reader's toggle instead of the OS preference, and prevents the book dark
  // variables from applying in reader light mode just because the OS is dark.
  result = bridgeBookDarkToAppToggle(result, scopeSelector);

  return result;
}

function bridgeBookDarkToAppToggle(css, scope) {
  var scopeRe = new RegExp(scope.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g');
  var out = '';
  var i = 0;
  while (i < css.length) {
    var at = css.indexOf('@media', i);
    if (at === -1) { out += css.slice(i); break; }
    out += css.slice(i, at);
    var open = css.indexOf('{', at);
    if (open === -1) { out += css.slice(at); break; }
    var prelude = css.slice(at + 6, open);
    var depth = 0;
    var j = open;
    for (; j < css.length; j++) {
      if (css[j] === '{') { depth++; }
      else if (css[j] === '}') {
        depth--;
        if (depth === 0) { break; }
      }
    }
    var isDarkMedia = /(^|[^a-z-])prefers-color-scheme\s*:\s*dark/.test(prelude) &&
                      !/prefers-color-scheme\s*:\s*light/.test(prelude);
    if (isDarkMedia) {
      // Replace the OS-driven @media block with a reader-dark-mode block so the
      // book dark palette only applies when the reader is in dark mode.
      var inner = css.slice(open + 1, j);
      var bridged = inner.replace(scopeRe, '.dark-mode ' + scope);
      out += '\n/* epub-browser: book dark palette follows reader .dark-mode toggle */\n' + bridged + '\n';
    } else {
      out += css.slice(at, j + 1);
    }
    i = j + 1;
  }
  return out;
}

// 移除 async，Kindle 兼容
function scopeEBStyles(scopeSelector) {
  if (!scopeSelector) scopeSelector = '[data-eb-styles]';
  var ebLinks = Array.prototype.slice.call(document.querySelectorAll('link.eb'));
  var ebStyles = Array.prototype.slice.call(document.querySelectorAll('style.eb'));
  
  var processLink = function(link) {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', link.href, true);
    xhr.onload = function() {
      if (xhr.status >= 200 && xhr.status < 300) {
        var scoped = scopeCSS(xhr.responseText, scopeSelector);
        var style = document.createElement('style');
        style.setAttribute('data-eb-scoped', 'true');
        style.textContent = scoped;
        link.parentNode.removeChild(link);
        document.head.appendChild(style);
      }
    };
    xhr.send();
  };
  
  for (var i = 0; i < ebLinks.length; i++) {
    processLink(ebLinks[i]);
  }
  
  for (var j = 0; j < ebStyles.length; j++) {
    var s = ebStyles[j];
    var scoped = scopeCSS(s.textContent, scopeSelector);
    var style = document.createElement('style');
    style.setAttribute('data-eb-scoped', 'true');
    style.textContent = scoped;
    s.parentNode.removeChild(s);
    document.head.appendChild(style);
  }
}

function initializeChapterBookshelf() {
    if (!window.initBookShelf) return false;
    window.initBookShelf();
    return true;
}

// Only the full reader installs this: the legacy Kindle reader keeps button navigation.
function installScrollChapterGesture(toggle, active, atBottom, next, previousToggle, atTop, previous) {
    if (!toggle) return;
    toggle.checked = localStorage.getItem('scrollNextChapter') !== 'false';
    if (previousToggle) {
        previousToggle.checked = localStorage.getItem('scrollPreviousChapter') !== 'false';
        previousToggle.addEventListener('change', function() {
            localStorage.setItem('scrollPreviousChapter', String(previousToggle.checked));
        });
    }
    var boundaryDirection = 0;
    var lastWheel = 0;
    var bottomSince = null;
    var bottomDistance = 0;
    var wheelCooldownUntil = 0;
    var touch = null;
    toggle.addEventListener('change', function() {
        localStorage.setItem('scrollNextChapter', String(toggle.checked));
    });
    function allowed(event) {
        var node = event.target;
        while (node && node !== document.body && node !== document.documentElement) {
            if (node.scrollHeight > node.clientHeight + 2 && window.getComputedStyle &&
                    /auto|scroll/.test(window.getComputedStyle(node).overflowY)) return false;
            node = node.parentElement;
        }
        return active() && !event.defaultPrevented &&
            !event.target.closest('a, button, input, textarea, select, [contenteditable], [role="dialog"], .modal, .settings-panel, .book-toc-panel, .fancybox__container') &&
            !(document.querySelector && document.querySelector('[role="dialog"][aria-hidden="false"], .modal.is-visible, .modal.show, dialog[open]'));
    }
    function atBoundary(direction) {
        return direction > 0 ? toggle.checked && atBottom() :
            previousToggle && previousToggle.checked && atTop();
    }
    function navigate(direction) {
        if (direction > 0) next();
        else previous();
    }
    document.addEventListener('wheel', function(event) {
        var now = Date.now();
        var interrupted = now - lastWheel > 500;
        lastWheel = now;
        var direction = event.deltaY > 0 ? 1 : -1;
        if (!allowed(event) || event.ctrlKey || !event.deltaY ||
                Math.abs(event.deltaY) <= Math.abs(event.deltaX || 0) || !atBoundary(direction)) {
            bottomSince = null;
            bottomDistance = 0;
            return;
        }
        if (now < wheelCooldownUntil) return;
        if (boundaryDirection !== direction || interrupted) {
            bottomSince = null;
            bottomDistance = 0;
            boundaryDirection = direction;
        }
        if (bottomSince === null) bottomSince = now;
        // A continuous wheel stream must spend time at the boundary and travel
        // further; merely reaching the bottom must not turn the chapter.
        var pixels = Math.abs(event.deltaY) * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 800 : 1);
        bottomDistance += pixels;
        if (now - bottomSince >= 600 && bottomDistance >= 320) {
            bottomSince = null;
            bottomDistance = 0;
            wheelCooldownUntil = now + 1200;
            navigate(direction);
        }
    }, { passive: true });
    document.addEventListener('touchstart', function(event) {
        touch = null;
        if (event.touches.length === 1 && allowed(event)) {
            touch = { x: event.touches[0].clientX, y: event.touches[0].clientY, bottom: atBoundary(1), top: atBoundary(-1) };
        }
    }, { passive: true });
    document.addEventListener('touchend', function(event) {
        var start = touch;
        touch = null;
        if (!start || !allowed(event) || !event.changedTouches.length) return;
        var end = event.changedTouches[0];
        var delta = start.y - end.clientY;
        var direction = delta > 0 ? 1 : -1;
        if (Date.now() >= wheelCooldownUntil && Math.abs(delta) > 120 && Math.abs(delta) > Math.abs(start.x - end.clientX) &&
                (direction > 0 ? start.bottom : start.top) && atBoundary(direction)) {
            wheelCooldownUntil = Date.now() + 1200;
            navigate(direction);
        }
    }, { passive: true });
    document.addEventListener('touchcancel', function() { touch = null; }, { passive: true });
}

function initScript() {
    var i18n = window.EpubBrowserI18n;
    function showLoading() {
        var overlay = document.getElementById('contentLoading');
        if (overlay) overlay.classList.add('is-visible');
    }
    
    function hideLoading() {
        var overlay = document.getElementById('contentLoading');
        if (overlay) overlay.classList.remove('is-visible');
    }

    scopeEBStyles();

    var path = window.location.pathname;
    var pathParts = path.split('/').filter(function(item) { return item !== ''; });
    var book_hash = pathParts[pathParts.indexOf('book') + 1];
    var chapter_index = pathParts[pathParts.indexOf('book') + 2];
    chapter_index = chapter_index.replace("chapter_", "").replace(".html", "");

    var paginationModeToggle = document.getElementById('paginationModeToggle');
    var paginationInfo = document.getElementById('paginationInfo');
    var paginationToolbarControls = paginationInfo.querySelectorAll('[data-pagination-toolbar-control]');
    var currentPageEl = document.getElementById('currentPage');
    var totalPagesEl = document.getElementById('totalPages');
    var prevPageBtn = document.getElementById('prevPage');
    var nextPageBtn = document.getElementById('nextPage');
    var contentContainer = document.querySelector('.eb-content-container');
    var content = document.getElementById('eb-content');
    var cacheBook = {
        id: content.getAttribute('data-book-hash'),
        version: content.getAttribute('data-book-version')
    };
    var pageJumpToggle = document.getElementById('pageJumpToggle');
    var pageJumpPopover = document.getElementById('paginationPageJumpPopover');
    var pageJumpRange = document.getElementById('paginationPageJumpRange');
    var pageJumpInput = document.getElementById('pageJumpInput');
    var goToPageBtn = document.getElementById('goToPage');
    var progressFill = document.getElementById('progressBar');
    var readingProgressContainer = document.querySelector('.reading-progress-container');
    var clickPageToggle = document.getElementById('clickPageToggle');
    var mobilePageJumpBtn = document.getElementById('mobilePageJumpBtn');

    function getStorageKey(mode) {
        return mode + '_' + book_hash + '_' + chapter_index;
    }
    
    var isPaginationMode = false;
    var isContinuousScroll = false;
    installScrollChapterGesture(document.getElementById('scrollNextChapterToggle'), function() {
        return !isPaginationMode && !isContinuousScroll && !isLoadingChapter && !readerChapterXhr;
    }, function() {
        var root = document.scrollingElement || document.documentElement;
        return root.scrollTop + window.innerHeight >= root.scrollHeight - 2;
    }, function() {
        var href = readerChapterHref('.next-chapter');
        if (href && isDifferentScrollingChapter(href)) return navigateReaderChapter(href, { history: true, gesture: true });
    }, document.getElementById('scrollPreviousChapterToggle'), function() {
        return (document.scrollingElement || document.documentElement).scrollTop <= 2;
    }, function() {
        var href = readerChapterHref('.prev-chapter');
        if (href && isDifferentScrollingChapter(href)) return navigateReaderChapter(href, { history: true, scrollEnd: true, gesture: true });
    });
    var loadPreviousOnScroll = localStorage.getItem('continuousScrollLoadPrevious') !== 'false';
    var currentPage = 0;
    var totalPages = 0;
    var contentWidth = 0;
    var pageWidth = 0;
    var pageHeight = 0;
    var paginationResizeObserver = null;
    var paginationWindowResizeBound = false;
    var paginationWidthSyncPending = false;
    var pageJumpCloseTimer = null;
    var readerTapGesture = null;
    var pendingReaderTapTimer = null;
    var isClickPageEnabled = false;
    var loadedChapters = {};  // 记录已加载的章节 {chapterIndex: true}
    var isLoadingChapter = false;  // 防止重复加载
    var maxScrollTopSoFar = 0;  // 连续滚动模式下，跟踪用户向下滚过的最远位置
    var continuousChapterWindow = null;
    var visibleChapterIndex = parseInt(chapter_index, 10);
    var activeReaderChapterRequest = 0;
    var readerChapterXhr = null;
    var readerChapterLoadingTimer = null;
    var readerChapterBusyLink = null;
    var continuousChapterXhr = null;
    var activeContinuousChapterRequest = 0;

    function dispatchChapterContentLifecycle(type, rootNode) {
        if (!rootNode || typeof window.CustomEvent !== 'function') return;
        window.dispatchEvent(new CustomEvent('epub-browser:chapter-content-' + type, {
            detail: { root: rootNode }
        }));
    }

    function getReadingPreference(key) {
        return localStorage.getItem(key);
    }

    function setReadingPreference(key, value) {
        localStorage.setItem(key, value);
    }

    function applyReadingProgressBarVisibility(visible) {
        if (!readingProgressContainer) return;
        var className = window.EpubReadingProgress
            ? window.EpubReadingProgress.progressBarClass(visible)
            : (visible ? '' : 'is-progress-bar-hidden');
        readingProgressContainer.classList.toggle('is-progress-bar-hidden', className !== '');
    }

    var keepMobileToolbarVisible = getReadingPreference('keepMobileToolbarVisible') === 'true';
    var showReadingProgressBar = window.EpubReadingProgress
        ? window.EpubReadingProgress.showProgressBar(getReadingPreference('showReadingProgressBar'))
        : getReadingPreference('showReadingProgressBar') !== 'false';
    var showDesktopChapterSidebar = getReadingPreference('desktopChapterSidebar') === 'true';
    var autoHideDesktopChapterSidebar = getReadingPreference('autoHideDesktopChapterSidebar') === 'true';
    var autoHideDesktopToolbar = getReadingPreference('autoHideDesktopToolbar') === 'true';
    var arrowKeyNavigationEnabled = window.EpubReaderLayout
        ? window.EpubReaderLayout.readingPreferenceEnabled(getReadingPreference('arrowKeyNavigation'))
        : getReadingPreference('arrowKeyNavigation') !== 'false';
    var spaceKeyNavigationEnabled = window.EpubReaderLayout
        ? window.EpubReaderLayout.readingPreferenceEnabled(getReadingPreference('spaceKeyNavigation'))
        : getReadingPreference('spaceKeyNavigation') !== 'false';
    applyReadingProgressBarVisibility(showReadingProgressBar);

    function applyDesktopToolbarPreference() {
        if (window.EpubReaderLayout && window.EpubReaderLayout.applyDesktopToolbarAutoHide) {
            window.EpubReaderLayout.applyDesktopToolbarAutoHide(document, autoHideDesktopToolbar);
            return;
        }
        document.body.classList.toggle('desktop-toolbar-auto-hide', autoHideDesktopToolbar);
    }

    applyDesktopToolbarPreference();

    function readerPageWidthPx() {
        var value = parseFloat(
            window.getComputedStyle(document.documentElement).getPropertyValue('--reader-page-width')
        );
        return isFinite(value) && value > 0 ? value : 1000;
    }

    function desktopChapterSidebarFits() {
        if (!window.EpubReaderLayout || !window.EpubReaderLayout.desktopChapterSidebarWidth) {
            return window.innerWidth >= 1360;
        }
        return window.EpubReaderLayout.desktopChapterSidebarWidth(
            window.innerWidth,
            readerPageWidthPx()
        ) > 0;
    }

    function applyDesktopChapterSidebar() {
        var isVisible = showDesktopChapterSidebar && !isPaginationMode && desktopChapterSidebarFits();
        document.body.classList.toggle('desktop-chapter-sidebar', isVisible);
        if (window.EpubReaderLayout && window.EpubReaderLayout.applyDesktopChapterSidebarAutoHide) {
            window.EpubReaderLayout.applyDesktopChapterSidebarAutoHide(
                document,
                isVisible,
                autoHideDesktopChapterSidebar
            );
        } else {
            document.body.classList.toggle(
                'desktop-chapter-sidebar-auto-hide',
                isVisible && autoHideDesktopChapterSidebar
            );
        }
        var persistentDrawer = document.getElementById('bookHomeFloating');
        if (persistentDrawer && !persistentDrawer.classList.contains('active')) {
            persistentDrawer.setAttribute('aria-hidden', isVisible ? 'false' : 'true');
        }
    }

    var fontSizeSlider = document.getElementById('fontSizeSlider');
    var fontSizes = fontSizeSlider ? fontSizeSlider.dataset.sizesRem.split(',') : [];
    var fontSize = fontSizeSlider ? getReadingPreference('font_size') : null;
    var pageWidthPreset = "3";
    var fontFamily = "ebook-default";
    var fontFamilyInput = null;
    var supportedFonts = getAvailableFonts();
    
    // 替换箭头函数
    supportedFonts.forEach(function(item) {
        var opt = document.createElement('option');
        opt.value = item;
        opt.textContent = item;
        document.getElementById('fontFamilySelect').appendChild(opt);
    });

    var currentPaginationMode = "false";
    if (window.epubBrowserCache && window.epubBrowserCache.turning) {
        currentPaginationMode = window.epubBrowserCache.turning;
    } else {
        currentPaginationMode = localStorage.getItem('turning') || "false";
        if (currentPaginationMode) {
            if (!window.epubBrowserCache) window.epubBrowserCache = {};
            window.epubBrowserCache.turning = currentPaginationMode;
        }
    }
    isPaginationMode = currentPaginationMode == "true";

    // 连续滚动模式状态（仅在非翻页模式下生效）
    if (!isPaginationMode) {
        if (window.epubBrowserCache && window.epubBrowserCache.continuousScroll !== undefined) {
            isContinuousScroll = window.epubBrowserCache.continuousScroll === 'true';
        } else {
            isContinuousScroll = localStorage.getItem('continuousScroll') === 'true';
            if (localStorage.getItem('continuousScroll') !== null) {
                if (!window.epubBrowserCache) window.epubBrowserCache = {};
                window.epubBrowserCache.continuousScroll = isContinuousScroll ? 'true' : 'false';
            }
        }
    }

    if (window.epubBrowserCache && window.epubBrowserCache.page_width) {
        pageWidthPreset = window.epubBrowserCache.page_width;
    } else {
        pageWidthPreset = localStorage.getItem('page_width') || "3";
        if (!window.epubBrowserCache) window.epubBrowserCache = {};
        window.epubBrowserCache.page_width = pageWidthPreset;
    }

    if (window.epubBrowserCache && window.epubBrowserCache.font_family) {
        fontFamily = window.epubBrowserCache.font_family;
    } else {
        fontFamily = localStorage.getItem('font_family') || "ebook-default";
        if (fontFamily) {
            if (!window.epubBrowserCache) window.epubBrowserCache = {};
            window.epubBrowserCache.font_family = fontFamily;
        }
    }

    if (window.epubBrowserCache && window.epubBrowserCache.font_family_input) {
        fontFamilyInput = window.epubBrowserCache.font_family_input;
    } else {
        fontFamilyInput = localStorage.getItem('font_family_input');
        if (fontFamilyInput) {
            if (!window.epubBrowserCache) window.epubBrowserCache = {};
            window.epubBrowserCache.font_family_input = fontFamilyInput;
        }
    }
    updatePageWidth(pageWidthPreset, false);
    applyDesktopChapterSidebar();

    var desktopChapterSidebarResizeFrame = null;
    window.addEventListener('resize', function() {
        if (desktopChapterSidebarResizeFrame !== null) return;
        desktopChapterSidebarResizeFrame = window.requestAnimationFrame(function() {
            desktopChapterSidebarResizeFrame = null;
            applyDesktopChapterSidebar();
        });
    }, { passive: true });
    if (isPaginationMode) {
        updateFontSize(fontSize);
    } else {
        showLoading();
        requestAnimationFrame(function() {
            requestAnimationFrame(function() {
                updateFontSize(fontSize);
            });
        });
    }
    updateFontFamily(fontFamily, fontFamilyInput);

    document.addEventListener('keydown', handleKeyDown);

    document.querySelectorAll('.eb-content').forEach(function(item) {
        item.addEventListener('dblclick', function(e) {
            e.stopPropagation();
        });
    });

    if (isPaginationMode) {
        enablePaginationMode();
        content.addEventListener('scroll', function() {
            var sl = content.scrollLeft;
            var np = Math.round(sl / pageWidth);
            if (np !== currentPage && np >=0 && np < totalPages) {
                currentPage = np;
                currentPageEl.textContent = currentPage+1;
                pageJumpInput.value = currentPage+1;
                updateNavButtons();
                updateProgressIndicator();
                saveReadingProgress();
            }
        });
    } else {
        loadReadingProgress();
        if (isContinuousScroll) {
            initContinuousScroll();
        }
        if (hasSearchFragment()) {
            scheduleSearchLocate();
        } else if (window.location.hash) {
            window.requestAnimationFrame(function() {
                navigateReaderChapter(window.location.href, { history: false });
            });
        }
    }
    
    function savePaginationModeAndReload(nextMode) {
        isPaginationMode = typeof nextMode === 'boolean' ? nextMode : !isPaginationMode;
        if (isPaginationMode) {
            localStorage.setItem('turning', 'true');
        } else {
            localStorage.removeItem('turning');
        }
        if (!window.epubBrowserCache) window.epubBrowserCache = {};
        window.epubBrowserCache.turning = isPaginationMode ? 'true' : 'false';
        location.reload();
    }
    
    if (paginationModeToggle) {
        paginationModeToggle.checked = isPaginationMode;
        paginationModeToggle.addEventListener('change', function() {
            savePaginationModeAndReload(this.checked);
        });
    }
    function enablePaginationMode() {
        localStorage.setItem('turning', 'true');
        if (!window.epubBrowserCache) window.epubBrowserCache = {};
        window.epubBrowserCache.turning = 'true';
        
        document.body.classList.add('pagination-mode');
        contentContainer.classList.add('pagination-mode');
        
        toggleHideUnnecessary(true);
        for (var p = 0; p < paginationToolbarControls.length; p++) {
            paginationToolbarControls[p].hidden = false;
        }

        createPages();
        loadReadingProgress();
        updateNavButtons();
    }

    function toggleHideUnnecessary(hide) {
        var chapterTopBar = document.querySelector(".chapter-top-bar");
        var footer = document.querySelector("footer");
        if (hide) {
            chapterTopBar.style.display = 'none';
            footer.style.display = 'none';
        } else {
            chapterTopBar.style.display = '';
            footer.style.display = 'inherit';
        }
    }
    
    function disablePaginationMode() {
        localStorage.removeItem('turning');
        restoreOriginalContent();
    }

    function preprocessContent(c) {
        if (c.children && c.children.length === 1) {
            if (c.children[0].tagName === "DIV") {
                return preprocessContent(c.children[0]);
            }
        }
        return c.innerHTML;
    }

    function afterPaginationLayout(callback) {
        var schedule = window.requestAnimationFrame || function(fn) { return setTimeout(fn, 0); };
        schedule(function() {
            schedule(callback);
        });
    }

    function getPaginationCanvasWidth() {
        if (window.EpubReaderLayout && typeof window.EpubReaderLayout.getPaginationPageWidth === 'function') {
            return window.EpubReaderLayout.getPaginationPageWidth(contentContainer);
        }
        var rect = contentContainer.getBoundingClientRect();
        return rect.width || contentContainer.clientWidth;
    }

    function getPaginationScrollPosition(pageIndex) {
        if (window.EpubReaderLayout && typeof window.EpubReaderLayout.getPaginationScrollLeft === 'function') {
            return window.EpubReaderLayout.getPaginationScrollLeft(pageIndex, pageWidth);
        }
        return Math.round(pageIndex * pageWidth);
    }

    function paginationCanvasSizeChanged(nextWidth, nextHeight) {
        if (window.EpubReaderLayout && typeof window.EpubReaderLayout.paginationWidthChanged === 'function') {
            if (window.EpubReaderLayout.paginationWidthChanged(pageWidth, nextWidth)) return true;
        }
        return Math.abs(pageWidth - nextWidth) > 0.01 || Math.abs(pageHeight - nextHeight) > 0.01;
    }

    function paginationCanvasWidthChanged(nextWidth) {
        if (window.EpubReaderLayout && typeof window.EpubReaderLayout.paginationWidthChanged === 'function') {
            return window.EpubReaderLayout.paginationWidthChanged(pageWidth, nextWidth);
        }
        return Math.abs(pageWidth - nextWidth) > 0.01;
    }

    function syncPaginationCanvasWidth() {
        paginationWidthSyncPending = false;
        if (!isPaginationMode || !pageWidth) return;
        var nextWidth = getPaginationCanvasWidth();
        var nextHeight = contentContainer.clientHeight;
        if (!paginationCanvasSizeChanged(nextWidth, nextHeight)) return;
        var savedProgress = totalPages > 1 ? currentPage / (totalPages - 1) : 0;
        calculateTotalPages();
        showPage(Math.round(savedProgress * Math.max(0, totalPages - 1)));
    }

    function schedulePaginationCanvasSync() {
        if (paginationWidthSyncPending) return;
        paginationWidthSyncPending = true;
        afterPaginationLayout(syncPaginationCanvasWidth);
    }

    function watchPaginationCanvas() {
        if (!paginationWindowResizeBound) {
            window.addEventListener('resize', schedulePaginationCanvasSync, { passive: true });
            paginationWindowResizeBound = true;
        }
        if (!paginationResizeObserver && typeof window.ResizeObserver === 'function') {
            paginationResizeObserver = new window.ResizeObserver(function() {
                if (paginationCanvasWidthChanged(getPaginationCanvasWidth())) {
                    schedulePaginationCanvasSync();
                }
            });
            paginationResizeObserver.observe(contentContainer);
        }
    }
    
    function createPages(target) {
        if (!target) showLoading();
        var hasPDFPage = !!content.querySelector('[data-pdf-page-number]');
        if (hasPDFPage) dispatchChapterContentLifecycle('removed', content);
        var original = content.innerHTML;
        if (!hasPDFPage) dispatchChapterContentLifecycle('removed', content);
        content.innerHTML = original;
        dispatchChapterContentLifecycle('added', content);
        
        function layOutPages() {
            content.style.columnCount = 'auto';
            content.style.columnWidth = 'auto';
            content.style.columnFill = 'auto';
            content.style.columnGap = '0';
            content.style.overflowX = 'hidden';
            content.style.overflowY = 'hidden';
            content.style.scrollSnapType = 'none';
            content.style.scrollBehavior = 'auto';
            content.style.breakInside = 'auto';
            content.style.pageBreakInside = 'auto';
            content.style.orphans = 1;
            content.style.widows = 1;
            
            afterPaginationLayout(function() {
                calculateTotalPages();
                watchPaginationCanvas();
                if (target) scrollToPaginationTarget(target);
                else if (window.location.hash && !hasSearchFragment()) scrollToPaginationTarget({ hash: window.location.hash });
                if (hasSearchFragment()) scheduleSearchLocate();
                hideLoading();
                if (typeof Fancybox !== 'undefined') Fancybox.bind('#eb-content img', {});
            });
        }
        layOutPages();
    }

    function decodeChapterFragment(hash) {
        var value = hash.substring(1);
        try { return decodeURIComponent(value); }
        catch (error) { return value; }
    }

    function scrollToPaginationTarget(target) {
        var anchor = null;
        if (target.hash) {
            var anchorId = decodeChapterFragment(target.hash);
            var anchors = content.querySelectorAll('[id]');
            for (var i = 0; i < anchors.length; i++) {
                if (anchors[i].id === anchorId) {
                    anchor = anchors[i];
                    break;
                }
            }
        }
        var page = anchor && pageWidth ? Math.floor(anchor.offsetLeft / pageWidth) : 0;
        showPage(page);
    }

    function refreshPaginationChapter(target) {
        wrapAllElements('table', 'div', content);
        wrapAllElements('img', 'div', content);
        prepareChapterCodeBlocks(content);
        highlightCodeBlocks(content);
        currentPage = 0;
        totalPages = 0;
        setBookTocActiveChapter(target.index, true);
        selectReadingChapter(target.index);
        refreshChapterAnnotations(target, false);
        createPages(target);
    }
    
    function calculateTotalPages() {
        var w = getPaginationCanvasWidth();
        pageWidth = w;
        pageHeight = contentContainer.clientHeight;
        content.style.columnCount = 'auto';
        content.style.columnWidth = pageWidth + 'px';
        content.style.boxSizing = 'border-box';
        var sw = content.scrollWidth;
        var raw = sw / pageWidth;
        totalPages = Math.max(1, Math.ceil(raw - 0.1));
        totalPagesEl.textContent = totalPages;
        pageJumpRange.textContent = i18n.t('reader.pageRange', { total: totalPages });
        currentPageEl.textContent = currentPage+1;
        pageJumpInput.max = totalPages;
        pageJumpInput.value = currentPage+1;
    }
    
    function announceReadingSessionPageTurn() {
        window.dispatchEvent(new CustomEvent('epub:reader-page-turn'));
    }

    function showPage(idx, fromReaderNavigation) {
        if (idx < 0) idx = 0;
        if (idx >= totalPages) idx = totalPages-1;
        var pageChanged = idx !== currentPage;
        var pos = getPaginationScrollPosition(idx);
        content.scrollTo(pos, 0);
        currentPage = idx;
        currentPageEl.textContent = idx+1;
        totalPagesEl.textContent = totalPages;
        pageJumpInput.value = idx+1;
        updateProgressIndicator();
        updateNavButtons();
        saveReadingProgress();
        updateTocHighlight();
        if (fromReaderNavigation && pageChanged) announceReadingSessionPageTurn();
    }
    
    function updateNavButtons() {
        prevPageBtn.disabled = currentPage === 0 && !readerChapterHref('.prev-chapter');
        nextPageBtn.disabled = currentPage === totalPages - 1 && !readerChapterHref('.next-chapter');
    }

    function readerChapterHref(selector) {
        var link = document.querySelector(selector);
        return link ? link.getAttribute('href') : null;
    }

    function updateProgressIndicator() {
        var p = ((currentPage+1)/totalPages)*100;
        progressFill.style.width = p+'%';
    }
    
    async function restoreOriginalContent() {
        closePageJumpPopover(false);
        document.body.classList.remove('pagination-mode');
        contentContainer.classList.remove('pagination-mode');
        content.style.height = '';
        content.style.columnCount = '';
        content.style.columnFill = '';
        content.style.columnGap = '';
        toggleHideUnnecessary(false);
        for (var p = 0; p < paginationToolbarControls.length; p++) {
            paginationToolbarControls[p].hidden = true;
        }

        if (await window.EpubDialog.confirm({
            title: i18n.t('reader.exitTurning'),
            message: i18n.t('reader.exitTurningConfirm'),
            confirmText: i18n.t('reader.exitTurning')
        })) {
            location.reload();
        } else {
            enablePaginationMode();
        }
    }

    function saveReadingProgress() {
        if (isPaginationMode) {
            var key = getStorageKey("turning");
            localStorage.setItem(key, currentPage.toString());
        }
    }

    function currentSearchHit() {
        return window.EpubBookSearch && typeof window.EpubBookSearch.parseHash === 'function'
            ? window.EpubBookSearch.parseHash(window.location.hash)
            : null;
    }

    function hasSearchFragment() {
        return Boolean(currentSearchHit());
    }

    function searchLocateRoot() {
        if (!isContinuousScroll) return content;
        return content.querySelector('.continuous-chapter[data-chapter-index="' + chapter_index + '"]') || content;
    }

    function applySearchFragment() {
        var hit = currentSearchHit();
        if (!hit) return false;
        return window.EpubBookSearch.locate(searchLocateRoot(), hit, {
            pagination: isPaginationMode,
            pageWidth: pageWidth,
            container: content,
            showPage: function(page) { showPage(page); }
        });
    }

    function scheduleSearchLocate() {
        window.requestAnimationFrame(function() {
            window.requestAnimationFrame(function() {
                if (!applySearchFragment()) {
                    window.setTimeout(applySearchFragment, 120);
                }
            });
        });
    }

    function loadReadingProgress() {
        if (window.location.hash) {
            return;
        }
        if (isPaginationMode) {
            if (totalPages === 0) {
                setTimeout(loadReadingProgress, 100);
                return;
            }
            var key = getStorageKey("turning");
            var sp = localStorage.getItem(key);
            if (sp && parseInt(sp) > 0) {
                var pi = parseInt(sp,10);
                if (pi >=0 && pi < totalPages) {
                    showPage(pi);
                    showNotification(i18n.t('reader.progressLoadedPage', { page: pi + 1 }), 'info');
                }
            } else {
                showPage(0);
            }
        } else {
            // 连续滚动模式下不恢复滚动进度（章节位置通过 URL 记录）
            if (!isContinuousScroll) {
                var key = getStorageKey("scroll");
                var pos = localStorage.getItem(key);
                var wh = window.innerHeight;
                var scrollRestoreTimer = setTimeout(function() {
                    if (window.location.hash) return;
                    if (pos && parseInt(pos) > 0) {
                        window.scrollTo(0, parseInt(pos));
                        var total = document.documentElement.scrollHeight - wh;
                        var pct = Math.round((parseInt(pos)/total)*100);
                        showNotification(i18n.t('reader.progressLoadedPercent', { percent: pct }), 'info');
                    }
                }, 1000);
                // 用户在恢复前手动滚动则取消自动恢复
                var cancelScrollRestore = function() {
                    if (scrollRestoreTimer) {
                        clearTimeout(scrollRestoreTimer);
                        scrollRestoreTimer = null;
                    }
                    window.removeEventListener('scroll', cancelScrollRestore);
                    window.removeEventListener('wheel', cancelScrollRestore);
                    window.removeEventListener('touchstart', cancelScrollRestore);
                    window.removeEventListener('keydown', cancelScrollRestore);
                };
                window.addEventListener('scroll', cancelScrollRestore, { once: true });
                window.addEventListener('wheel', cancelScrollRestore, { once: true });
                window.addEventListener('touchstart', cancelScrollRestore, { once: true });
                window.addEventListener('keydown', cancelScrollRestore, { once: true });
            }
        }
    }

    function jumpToPage(value) {
        var n = parseInt(value,10);
        if (n >=1 && n <= totalPages) {
            showPage(n-1, true);
            return true;
        } else {
            showNotification(i18n.t('reader.pageRange', { total: totalPages }), 'warning');
            pageJumpInput.value = currentPage+1;
            return false;
        }
    }

    function openPageJumpPopover() {
        if (!isPaginationMode || !pageJumpPopover || !pageJumpToggle) return;
        if (pageJumpCloseTimer) {
            clearTimeout(pageJumpCloseTimer);
            pageJumpCloseTimer = null;
        }
        pageJumpRange.textContent = i18n.t('reader.pageRange', { total: totalPages });
        pageJumpInput.value = currentPage + 1;
        pageJumpPopover.hidden = false;
        pageJumpPopover.setAttribute('aria-hidden', 'false');
        pageJumpToggle.setAttribute('aria-expanded', 'true');
        pageJumpPopover.offsetWidth;
        pageJumpPopover.classList.add('is-open');
        window.requestAnimationFrame(function() {
            pageJumpInput.focus();
            pageJumpInput.select();
        });
    }

    function closePageJumpPopover(restoreFocus) {
        if (!pageJumpPopover || !pageJumpToggle || pageJumpPopover.hidden) return;
        pageJumpPopover.classList.remove('is-open');
        pageJumpPopover.setAttribute('aria-hidden', 'true');
        pageJumpToggle.setAttribute('aria-expanded', 'false');
        if (pageJumpCloseTimer) clearTimeout(pageJumpCloseTimer);
        pageJumpCloseTimer = setTimeout(function() {
            pageJumpPopover.hidden = true;
            pageJumpCloseTimer = null;
        }, 180);
        if (restoreFocus) pageJumpToggle.focus();
    }

    pageJumpToggle.addEventListener('click', function() {
        if (pageJumpPopover.hidden) openPageJumpPopover();
        else closePageJumpPopover(false);
    });

    goToPageBtn.addEventListener('click', function() {
        if (jumpToPage(pageJumpInput.value)) closePageJumpPopover(true);
    });

    document.addEventListener('pointerdown', function(e) {
        if (pageJumpPopover.hidden) return;
        if (!pageJumpPopover.contains(e.target) && !pageJumpToggle.contains(e.target)) {
            closePageJumpPopover(false);
        }
    });

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape' && !pageJumpPopover.hidden) {
            e.preventDefault();
            closePageJumpPopover(true);
        }
    });
    
    pageJumpInput.addEventListener('keydown', function(e) {
        if (e.key === 'Enter') {
            e.preventDefault();
            goToPageBtn.click();
        }
    });

    if (mobilePageJumpBtn) {
        mobilePageJumpBtn.addEventListener('click', async function() {
            if (!isPaginationMode || !window.EpubDialog) return;
            var value = await window.EpubDialog.prompt({
                title: i18n.t('reader.jump'),
                message: i18n.t('reader.pageRange', { total: totalPages }),
                inputLabel: i18n.t('reader.currentPage'),
                inputType: 'number',
                defaultValue: String(currentPage + 1),
                confirmText: i18n.t('reader.jump'),
                selectOnOpen: true
            });
            if (value !== null) jumpToPage(value);
        });
    }

    function chapterTargetFromUrl(url) {
        var link = document.createElement('a');
        link.href = url;
        var match = link.pathname.match(/\/chapter_(\d+)\.html$/);
        if (!match || link.origin !== window.location.origin) return null;
        // Compare path segments so deployments behind a URL prefix still
        // recognize their own book, and tolerate percent-encoded hashes.
        var parts = link.pathname.split('/');
        var bookIndex = parts.indexOf('book');
        if (bookIndex === -1) return null;
        var targetHash = parts[bookIndex + 1] || '';
        if (targetHash !== book_hash) {
            try {
                targetHash = decodeURIComponent(targetHash);
            } catch (error) {
                return null;
            }
            if (targetHash !== book_hash) return null;
        }
        // Chapter-local state such as `annotation` and `ai_result` must never
        // follow the reader into another chapter.  A hash is retained only
        // because a TOC entry can deliberately point at a section anchor.
        link.search = '';
        return {
            index: parseInt(match[1], 10),
            url: link.href,
            path: link.pathname,
            hash: link.hash
        };
    }

    function isDifferentScrollingChapter(url) {
        var target = chapterTargetFromUrl(url);
        return target && target.path !== window.location.pathname;
    }

    function copyChapterNavigationHref(current, incoming) {
        if (!current || !incoming) return;
        var href = incoming.getAttribute('href');
        if (href) current.setAttribute('href', href);
        else current.removeAttribute('href');
        if (current.classList.contains('prev-chapter') || current.classList.contains('next-chapter')) {
            current.setAttribute('aria-disabled', href ? 'false' : 'true');
        }
    }

    function syncChapterNavigationLinks(source) {
        copyChapterNavigationHref(
            document.querySelector('.prev-chapter'),
            source.querySelector('.prev-chapter')
        );
        copyChapterNavigationHref(
            document.querySelector('.next-chapter'),
            source.querySelector('.next-chapter')
        );
        var currentMobileLinks = document.querySelectorAll('.mobile-controls > a');
        for (var i = 0; i < currentMobileLinks.length; i++) {
            var link = currentMobileLinks[i];
            var incoming = Array.prototype.find.call(source.querySelectorAll('.mobile-controls > a'), function(item) {
                return item.id === link.id;
            });
            copyChapterNavigationHref(link, incoming);
        }
    }

    function syncChapterScopedControls(chapterIndex) {
        var controls = document.querySelectorAll(
            '[data-ai-learning-canvas], [data-ai-followup-drawer]'
        );
        for (var i = 0; i < controls.length; i++) {
            controls[i].setAttribute('data-chapter-index', chapterIndex);
        }
    }

    function refreshPartialChapterCanvas(chapterIndex) {
        if (
            window.EpubBrowserAICanvas &&
            typeof window.EpubBrowserAICanvas.refresh === 'function'
        ) {
            window.EpubBrowserAICanvas.refresh(chapterIndex);
        }
    }

    function syncChapterContentAttributes(source) {
        var attributes = [
            'lang', 'data-eb-styles', 'data-chapter-index', 'data-chapter-title',
            'data-book-hash', 'data-total-chapters'
        ];
        for (var i = 0; i < attributes.length; i++) {
            var name = attributes[i];
            if (source.hasAttribute(name)) content.setAttribute(name, source.getAttribute(name));
            else content.removeAttribute(name);
        }
    }

    function scrollToChapterTarget(target) {
        window.requestAnimationFrame(function() {
            var anchor = null;
            if (target.hash) {
                var anchorId = decodeChapterFragment(target.hash);
                var anchors = content.querySelectorAll('[id]');
                for (var i = 0; i < anchors.length; i++) {
                    if (anchors[i].id === anchorId) {
                        anchor = anchors[i];
                        break;
                    }
                }
            }
            content.setAttribute('tabindex', '-1');
            content.focus({ preventScroll: true });
            if (anchor) anchor.scrollIntoView({ behavior: 'auto', block: 'start' });
            else window.scrollTo(0, target.scrollEnd ? (document.scrollingElement || document.documentElement).scrollHeight : 0);
            if (hasSearchFragment()) scheduleSearchLocate();
        });
    }

    function refreshChapterAnnotations(target, continuous) {
        if (!window.AnnotationModule) return;
        window.AnnotationModule.init({
            bookHash: book_hash,
            chapterIndex: target.index
        }).then(function() {
            if (continuous) return refreshContinuousAnnotations();
            return focusRequestedAnnotation(true);
        }).catch(function() {
            showNotification(i18n.t('reader.annotationLoadFailed'), 'warning');
        });
    }

    function refreshNormalScrollChapter(target) {
        wrapAllElements('table', 'div', content);
        wrapAllElements('img', 'div', content);
        prepareChapterCodeBlocks(content);
        highlightCodeBlocks(content);
        if (typeof Fancybox !== 'undefined') Fancybox.bind('#eb-content img', {});
        generateToc();
        updateTocHighlight();
        setBookTocActiveChapter(target.index, true);
        selectReadingChapter(target.index);
        var readKey = 'eb_ci_' + target.index + (hasSearchFragment() ? '' : (target.hash || ''));
        localStorage.setItem(book_hash, readKey);
        refreshChapterAnnotations(target, false);
        scrollToChapterTarget(target);
    }

    function announceReadingSessionChapter(chapterIndex, chapterLabel) {
        if (!window.CustomEvent || !window.dispatchEvent) return;
        window.dispatchEvent(new CustomEvent('epub-browser:chapter-change', {
            detail: { chapterIndex: chapterIndex, chapterLabel: chapterLabel || '' }
        }));
    }

    function replaceReaderChapterContent(chapterContent, source, target) {
        if (window.AnnotationModule && typeof window.AnnotationModule.closeTransient === 'function') {
            window.AnnotationModule.closeTransient();
        }
        dispatchChapterContentLifecycle('removed', content);
        while (content.firstChild) content.removeChild(content.firstChild);
        var childNodes = chapterContent.childNodes;
        for (var i = 0; i < childNodes.length; i++) {
            content.appendChild(childNodes[i].cloneNode(true));
        }
        syncChapterContentAttributes(chapterContent);
        dispatchChapterContentLifecycle('added', content);
        syncChapterNavigationLinks(source);
        var pageTitle = source.querySelector('title');
        if (pageTitle) document.title = pageTitle.textContent;
        chapter_index = String(target.index);
        visibleChapterIndex = target.index;
        pendingAnnotationId = requestedAnnotationId();
        syncChapterScopedControls(target.index);
        refreshPartialChapterCanvas(target.index);
        announceReadingSessionChapter(
            target.index,
            content.getAttribute('data-chapter-title') || ''
        );
    }

    function updateReaderChapterHistory(target, options) {
        if (options.history !== false) {
            window.history.pushState({chapterIndex: target.index}, '', target.url);
        } else {
            window.history.replaceState({chapterIndex: target.index}, '', target.url);
        }
    }

    function requestBookContent(url, done, failed, options) {
        if (window.EpubBrowserBookCache) {
            return window.EpubBrowserBookCache.request(cacheBook, url, done, failed, options);
        }
        var xhr = new XMLHttpRequest();
        xhr.open('GET', url, true);
        xhr.timeout = 15000;
        xhr.onload = function() {
            if (xhr.status < 200 || xhr.status >= 300 || done(xhr.responseText) === false) failed();
        };
        xhr.onerror = xhr.ontimeout = failed;
        xhr.send();
        return xhr;
    }

    var chapterPrefetch = window.EpubChapterPrefetch
        ? window.EpubChapterPrefetch.create({
            urlFor: getChapterUrl,
            request: function(url, done) {
                var request = requestBookContent(url, done, function() { done(null); }, { prefetch: true });
                return function() { request.abort(); };
            }
        })
        : null;

    function scheduleNextChapterPrefetch() {
        // Continuous reading already appends the next chapter through
        // loadNextChapter(); requesting the same page twice would be wasted.
        if (!chapterPrefetch || isContinuousScroll) return;
        chapterPrefetch.afterChapterRendered(
            parseInt(chapter_index, 10),
            parseInt(content.getAttribute('data-total-chapters'), 10)
        );
    }

    function navigateReaderChapter(url, options) {
        options = options || {};
        var target = chapterTargetFromUrl(url);
        if (!target) return false;
        target.scrollEnd = options.scrollEnd === true;

        var status = document.getElementById('chapterNavigationStatus');
        var loading = document.getElementById('chapterNavigationLoading');
        var error = document.getElementById('chapterNavigationError');
        var retry = document.getElementById('chapterNavigationRetry');
        function clearFeedback() {
            clearTimeout(readerChapterLoadingTimer);
            readerChapterLoadingTimer = null;
            if (readerChapterBusyLink) readerChapterBusyLink.removeAttribute('aria-busy');
            readerChapterBusyLink = null;
            status.hidden = true;
            content.removeAttribute('aria-busy');
            retry.onclick = null;
        }
        activeReaderChapterRequest += 1;
        var requestId = activeReaderChapterRequest;
        if (readerChapterXhr) readerChapterXhr.abort();
        readerChapterXhr = null;
        clearFeedback();

        if (!isContinuousScroll && target.index === parseInt(chapter_index, 10)) {
            if (!target.hash) return false;
            closeReaderDrawers(false);
            updateReaderChapterHistory(target, options);
            setBookTocActiveChapter(target.index, true);
            if (isPaginationMode) scrollToPaginationTarget(target);
            else scrollToChapterTarget(target);
            return true;
        }
        closeReaderDrawers(false);
        if (isContinuousScroll) {
            var loadedChapter = content.querySelector(
                '.continuous-chapter[data-chapter-index="' + target.index + '"]'
            );
            if (loadedChapter) {
                updateReaderChapterHistory(target, options);
                visibleChapterIndex = target.index;
                syncContinuousNavigation(target.index);
                selectReadingChapter(target.index);
                setBookTocActiveChapter(target.index, true);
                localStorage.setItem(book_hash, 'eb_ci_' + target.index + (hasSearchFragment() ? '' : (target.hash || '')));
                announceReadingSessionChapter(
                    target.index,
                    loadedChapter.getAttribute('data-chapter-title') || ''
                );
                scrollToContinuousChapterTarget(target, loadedChapter);
                return true;
            }
        }
        // A prefetched page is only usable when it still passes the same
        // chapter/book checks as a network response; otherwise fall through.
        var cached = chapterPrefetch ? chapterPrefetch.take(target.index) : null;
        if (cached && applyReaderChapterResponse(cached, target, options)) return true;

        if (options.link) {
            readerChapterBusyLink = options.link;
            readerChapterBusyLink.setAttribute('aria-busy', 'true');
        }
        content.setAttribute('aria-busy', 'true');
        function showChapterLoading() {
            if (requestId !== activeReaderChapterRequest) return;
            status.hidden = false;
            loading.hidden = false;
            error.hidden = true;
            retry.hidden = true;
        }
        if (options.gesture) showChapterLoading();
        else readerChapterLoadingTimer = setTimeout(showChapterLoading, 150);

        function finish(success) {
            if (requestId !== activeReaderChapterRequest) return;
            readerChapterXhr = null;
            clearFeedback();
            if (success) return;
            status.hidden = false;
            loading.hidden = true;
            error.hidden = false;
            retry.hidden = false;
            retry.onclick = function() { navigateReaderChapter(url, options); };
        }
        readerChapterXhr = requestBookContent(url, function(html) {
            if (requestId !== activeReaderChapterRequest) return;
            if (!applyReaderChapterResponse(html, target, options)) return false;
            finish(true);
        }, function() { finish(false); });
        return true;
    }

    function applyReaderChapterResponse(html, target, options) {
        var tempDiv = document.createElement('div');
        tempDiv.innerHTML = html;
        var chapterContent = tempDiv.querySelector('#eb-content');
        if (
            !chapterContent ||
            parseInt(chapterContent.getAttribute('data-chapter-index'), 10) !== target.index ||
            chapterContent.getAttribute('data-book-hash') !== content.getAttribute('data-book-hash')
        ) {
            return false;
        }
        updateReaderChapterHistory(target, options);
        if (isContinuousScroll) {
            replaceContinuousChapterWindow(target, chapterContent, tempDiv);
        } else {
            replaceReaderChapterContent(chapterContent, tempDiv, target);
            if (isPaginationMode) refreshPaginationChapter(target);
            else refreshNormalScrollChapter(target);
        }
        scheduleNextChapterPrefetch();
        return true;
    }

    function wireReaderChapterNavigation() {
        var links = document.querySelectorAll(
            '.prev-chapter, .next-chapter, .mobile-controls > a'
        );
        for (var i = 0; i < links.length; i++) {
            links[i].addEventListener('click', function(event) {
                if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                if (isContinuousScroll) updateContinuousReadingChapter();
                if (!this.getAttribute('href') || !isDifferentScrollingChapter(this.href)) return;
                event.preventDefault();
                navigateReaderChapter(this.href, { history: true, link: this });
            });
        }
    }

    window.addEventListener('popstate', function() {
        navigateReaderChapter(window.location.href, { history: false });
        if (hasSearchFragment()) scheduleSearchLocate();
    });
    window.addEventListener('hashchange', function() {
        if (hasSearchFragment()) scheduleSearchLocate();
        else if (window.location.hash) navigateReaderChapter(window.location.href, { history: false });
    });
    window.addEventListener('epub-browser:book-search-locate', function() {
        scheduleSearchLocate();
    });
    window.addEventListener('epub-browser:book-search-navigate', function(event) {
        event.preventDefault();
        var href = event.detail && event.detail.href;
        if (!href) return;
        var target = chapterTargetFromUrl(href);
        if (target && !isContinuousScroll && target.path === window.location.pathname) {
            try {
                window.history.pushState({ chapterIndex: target.index }, '', href);
            } catch (error) {
                window.location.assign(href);
                return;
            }
            scheduleSearchLocate();
            return;
        }
        // Fall back to a regular page load whenever the reader cannot adopt
        // the URL in place, so a result never turns into a dead click.
        if (!navigateReaderChapter(href, { history: true })) {
            window.location.assign(href);
        }
    });
    content.addEventListener('click', function(event) {
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        var link = event.target.closest('a[href]');
        if (!link || link.hasAttribute('download') || (link.target && link.target !== '_self')) return;
        // PDF destinations are handled by the PDF adapter.
        if (content.querySelector('[data-pdf-page-number]')) return;
        var href = link.getAttribute('href');
        if (href.charAt(0) === '#' && isContinuousScroll) {
            var section = link.closest('.continuous-chapter');
            if (section) href = getChapterUrl(section.getAttribute('data-chapter-index')) + href;
        }
        if (navigateReaderChapter(href, { history: true })) event.preventDefault();
    });
    wireReaderChapterNavigation();
    
    function handleKeyDown(e) {
        if (
            !window.EpubReaderLayout ||
            !window.EpubReaderLayout.allowsReaderNavigationEvent(
                e,
                arrowKeyNavigationEnabled,
                spaceKeyNavigationEnabled
            )
        ) return;
        if (isPaginationMode) {
            switch(e.key) {
                case 'ArrowLeft':
                    e.preventDefault();
                    if (currentPage>0) showPage(currentPage-1, true);
                    else {
                        var prev = document.querySelector(".prev-chapter").href;
                        if (prev === location.href) showNotification(i18n.t('reader.firstChapter'), 'warning');
                        else navigateReaderChapter(prev, { history: true });
                    }
                    break;
                case ' ':
                case 'Space':
                case 'ArrowRight':
                    e.preventDefault();
                    if (currentPage < totalPages-1) showPage(currentPage+1, true);
                    else {
                        var next = document.querySelector(".next-chapter").href;
                        if (next === location.href) showNotification(i18n.t('reader.lastChapter'), 'warning');
                        else navigateReaderChapter(next, { history: true });
                    }
                    break;
            }
        } else {
            switch(e.key) {
                case 'ArrowLeft':
                    e.preventDefault();
                    // 连续滚动模式下，用浏览器前进/后退替代跳转
                    if (isContinuousScroll) {
                        window.history.back();
                    } else {
                        var prev = document.querySelector(".prev-chapter").href;
                        if (prev === location.href) showNotification(i18n.t('reader.first'), 'warning');
                        else navigateReaderChapter(prev, { history: true });
                    }
                    break;
                case ' ':
                case 'ArrowDown':
                case 'Space':
                    var sh = document.documentElement.scrollHeight;
                    var ch = document.documentElement.clientHeight;
                    var st = document.documentElement.scrollTop || document.body.scrollTop;
                    if (st+ch < sh) break;
                case 'ArrowRight':
                    e.preventDefault();
                    // 连续滚动模式下，滚动到底部时用浏览器前进替代跳转
                    if (isContinuousScroll) {
                        window.history.forward();
                    } else {
                        var next = document.querySelector(".next-chapter").href;
                        if (next === location.href) showNotification(i18n.t('reader.last'), 'warning');
                        else navigateReaderChapter(next, { history: true });
                    }
                    break;
            }
        }
    }

    prevPageBtn.addEventListener('click', function() {
        if (currentPage>0) showPage(currentPage-1, true);
        else {
            var prev = document.querySelector(".prev-chapter").href;
            if (prev === location.href) showNotification(i18n.t('reader.first'), 'warning');
            else navigateReaderChapter(prev, { history: true });
        }
    });
    
    nextPageBtn.addEventListener('click', function() {
        if (currentPage < totalPages-1) showPage(currentPage+1, true);
        else {
            var next = document.querySelector(".next-chapter").href;
            if (next === location.href) showNotification(i18n.t('reader.last'), 'warning');
            else navigateReaderChapter(next, { history: true });
        }
    });

    function cancelPendingReaderTap() {
        if (!pendingReaderTapTimer) return;
        clearTimeout(pendingReaderTapTimer);
        pendingReaderTapTimer = null;
    }

    function beginReaderTapGesture(e) {
        if (e.isPrimary === false) return;
        cancelPendingReaderTap();
        readerTapGesture = {
            pointerId: e.pointerId,
            pointerType: e.pointerType || 'mouse',
            startX: e.clientX,
            startY: e.clientY,
            startedAt: Date.now(),
            duration: 0,
            moved: false,
            cancelled: false
        };
    }

    function moveReaderTapGesture(e) {
        if (!readerTapGesture || e.pointerId !== readerTapGesture.pointerId) return;
        if (Math.hypot(e.clientX - readerTapGesture.startX, e.clientY - readerTapGesture.startY) > 10) {
            readerTapGesture.moved = true;
            cancelPendingReaderTap();
        }
    }

    function endReaderTapGesture(e) {
        if (!readerTapGesture || e.pointerId !== readerTapGesture.pointerId) return;
        moveReaderTapGesture(e);
        readerTapGesture.duration = Date.now() - readerTapGesture.startedAt;
        readerTapGesture.endedAt = Date.now();
    }

    function cancelReaderTapGesture(e) {
        if (readerTapGesture && (!e || e.pointerId === readerTapGesture.pointerId)) {
            readerTapGesture.cancelled = true;
        }
        cancelPendingReaderTap();
    }

    function readerTapTargetIsInteractive(t) {
        if (!t || !t.tagName) return true;
        var tn = t.tagName.toLowerCase();
        if (tn === 'a' || tn === 'button' || tn === 'input' || tn === 'textarea' || tn === 'select' || tn === 'img') return true;
        return !!(
            t.closest('a, button, input, textarea, select, img') ||
            t.closest('.settings-modal, .reading-controls, .toc-container, .fancybox__container, .top-controls, .mobile-controls')
        );
    }

    function readerTapCanActivate(e) {
        var gesture = readerTapGesture;
        readerTapGesture = null;
        if (!gesture || gesture.cancelled || gesture.moved || gesture.duration > 450) return false;
        if (!gesture.endedAt || Date.now() - gesture.endedAt > 800) return false;
        if (readerTapTargetIsInteractive(e.target)) return false;
        var selection = window.getSelection ? window.getSelection() : null;
        if (selection && !selection.isCollapsed) {
            cancelPendingReaderTap();
            return false;
        }
        return true;
    }

    function runReaderTapAction(action, pointerType) {
        var activate = function() {
            pendingReaderTapTimer = null;
            var selection = window.getSelection ? window.getSelection() : null;
            if (selection && !selection.isCollapsed) return;
            action();
        };
        if (pointerType === 'mouse') {
            pendingReaderTapTimer = setTimeout(activate, 240);
        } else {
            activate();
        }
    }

    function handleClickPage(e) {
        if (!isPaginationMode) return;
        if (e.type === 'dblclick' || e.detail > 1) {
            cancelPendingReaderTap();
            return;
        }
        var pointerType = readerTapGesture ? readerTapGesture.pointerType : 'mouse';
        if (!readerTapCanActivate(e)) return;
        var t = e.target;
        var w = window.innerWidth;
        var l = w*0.3;
        var r = w*0.7;
        if (isClickPageEnabled && e.clientX < l) {
            e.preventDefault();
            runReaderTapAction(function() { prevPageBtn.click(); }, pointerType);
        } else if (isClickPageEnabled && e.clientX > r) {
            e.preventDefault();
            runReaderTapAction(function() { nextPageBtn.click(); }, pointerType);
        } else if (isMobile() && content.contains(t)) {
            var rect = content.getBoundingClientRect();
            var cx = rect.left + rect.width / 2;
            var cy = rect.top + rect.height / 2;
            var centerWidth = rect.width * 0.3;
            var centerHeight = rect.height * 0.3;
            if (Math.abs(e.clientX - cx) < centerWidth && Math.abs(e.clientY - cy) < centerHeight) {
                runReaderTapAction(togglePureMode, pointerType);
            }
        }
    }
    
    function initClickPageState() {
        var savedClickPageState = null;
        if (window.epubBrowserCache && typeof window.epubBrowserCache.clickPageEnabled === 'string') {
            savedClickPageState = window.epubBrowserCache.clickPageEnabled;
        } else {
            savedClickPageState = localStorage.getItem('clickPageEnabled');
            if (savedClickPageState !== null) {
                if (!window.epubBrowserCache) window.epubBrowserCache = {};
                window.epubBrowserCache.clickPageEnabled = savedClickPageState;
            }
        }
        isClickPageEnabled = savedClickPageState === 'true';
        if (savedClickPageState === null && isPaginationMode) {
            isClickPageEnabled = true;
            saveClickPageState();
        }
        updateClickPageButton();
    }
    
    function saveClickPageState() {
        localStorage.setItem('clickPageEnabled', isClickPageEnabled.toString());
        if (!window.epubBrowserCache) window.epubBrowserCache = {};
        window.epubBrowserCache.clickPageEnabled = isClickPageEnabled.toString();
    }
    
    function updateClickPageButton() {
        if (!clickPageToggle) return;
        clickPageToggle.checked = isClickPageEnabled;
        clickPageToggle.disabled = !isPaginationMode;
        clickPageToggle.setAttribute('aria-disabled', clickPageToggle.disabled ? 'true' : 'false');
    }
    
    initClickPageState();
    document.body.addEventListener('pointerdown', beginReaderTapGesture, true);
    document.body.addEventListener('pointermove', moveReaderTapGesture, true);
    document.body.addEventListener('pointerup', endReaderTapGesture, true);
    document.body.addEventListener('pointercancel', cancelReaderTapGesture, true);
    document.body.addEventListener('click', handleClickPage);
    document.body.addEventListener('dblclick', handleClickPage);
    document.addEventListener('selectionchange', function() {
        var selection = window.getSelection ? window.getSelection() : null;
        if (selection && !selection.isCollapsed) cancelPendingReaderTap();
    });
    
    var isPureModeEnabled = false;
    function initPureModeState() {
        if (!isMobile()) return;
        if (window.epubBrowserCache && window.epubBrowserCache.pureModeEnabled) {
            isPureModeEnabled = window.epubBrowserCache.pureModeEnabled === 'true';
        } else {
            isPureModeEnabled = localStorage.getItem('pureModeEnabled') === 'true';
            if (localStorage.getItem('pureModeEnabled')) {
                if (!window.epubBrowserCache) window.epubBrowserCache = {};
                window.epubBrowserCache.pureModeEnabled = localStorage.getItem('pureModeEnabled');
            }
        }
        applyPureModeState(false);
    }

    function applyPureModeState(syncPagination) {
        if (isMobile() && isPaginationMode && isPureModeEnabled) {
            document.body.classList.add('pure-reading-mode');
        } else {
            document.body.classList.remove('pure-reading-mode');
        }
        if (syncPagination && isPaginationMode) schedulePaginationCanvasSync();
    }
    
    function savePureModeState() {
        localStorage.setItem('pureModeEnabled', isPureModeEnabled.toString());
        if (!window.epubBrowserCache) window.epubBrowserCache = {};
        window.epubBrowserCache.pureModeEnabled = isPureModeEnabled.toString();
    }
    
    function togglePureMode() {
        if (!isPaginationMode) {
            showNotification(i18n.t('reader.onlyPageMode'), 'info');
            return;
        }
        isPureModeEnabled = !isPureModeEnabled;
        savePureModeState();
        applyPureModeState(true);
        if (isPureModeEnabled) {
            showNotification(i18n.t('reader.pureModeOn'), 'info');
        } else {
            showNotification(i18n.t('reader.pureModeOff'), 'info');
        }
    }
    
    function isMobile() {
        return window.innerWidth <= 768 || /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent);
    }
    
    var reloadPagesBtn = document.getElementById('reloadPages');
    if (reloadPagesBtn) {
        reloadPagesBtn.addEventListener('click', function() {
            if (isPaginationMode) {
                showLoading();
                var save = currentPage;
                setTimeout(function() {
                    createPages();
                    setTimeout(function() {
                        showPage(save);
                        hideLoading();
                        showNotification(i18n.t('reader.reloaded'), 'info');
                    }, 500);
                }, 200);
            } else {
                showNotification(i18n.t('reader.onlyPageMode'), 'info');
            }
        });
    }

    initPureModeState();
    
    if (clickPageToggle) {
        clickPageToggle.addEventListener('change', function() {
            if (!isPaginationMode) {
                this.checked = isClickPageEnabled;
                return;
            }
            isClickPageEnabled = this.checked;
            saveClickPageState();
            updateClickPageButton();
            showNotification(i18n.t(isClickPageEnabled ? 'reader.clickPageOn' : 'reader.clickPageOff'), 'info');
        });
    }
    
    function customCssFunc() {
        var cssInput = document.getElementById('customCssInput');
        var saveBtn = document.getElementById('saveCssBtn');
        var saveDefaultBtn = document.getElementById('saveAsDefaultBtn');
        var resetBtn = document.getElementById('resetCssBtn');
        var previewBtn = document.getElementById('previewCssBtn');
        var loadDefaultBtn = document.getElementById('loadDefaultBtn');
        var key = 'custom_css_' + book_hash;
        var defKey = 'custom_css_default';
        
        function load() {
            var saved = localStorage.getItem(key);
            if (saved) {
                cssInput.value = saved;
                apply(saved);
                return;
            }
            var def = localStorage.getItem(defKey);
            if (def) {
                cssInput.value = def;
                apply(def);
            }
        }
        
        function apply(css) {
            var old = document.getElementById('custom-user-css');
            if (old) old.remove();
            if (css.trim()) {
                var s = document.createElement('style');
                s.id = 'custom-user-css';
                s.textContent = css;
                document.head.appendChild(s);
            }
        }
        
        saveBtn.addEventListener('click', function() {
            var v = cssInput.value;
            localStorage.setItem(key, v);
            apply(v);
            showNotification(i18n.t('settings.saved'), 'success');
        });
        
        saveDefaultBtn.addEventListener('click', async function() {
            if (await window.EpubDialog.confirm({
                title: i18n.t('settings.saveAsDefault'),
                message: i18n.t('settings.saveAsDefaultConfirm'),
                confirmText: i18n.t('settings.saveAsDefault')
            })) {
                localStorage.setItem(defKey, cssInput.value);
                showNotification(i18n.t('settings.defaultSaved'), 'success');
            }
        });
        
        loadDefaultBtn.addEventListener('click', async function() {
            var d = localStorage.getItem(defKey);
            if (!d) {
                showNotification(i18n.t('settings.noDefault'), 'warning');
                return;
            }
            if (await window.EpubDialog.confirm({
                title: i18n.t('settings.loadDefault'),
                message: i18n.t('settings.loadDefaultConfirm'),
                confirmText: i18n.t('settings.loadDefault')
            })) {
                cssInput.value = d;
                apply(d);
                showNotification(i18n.t('settings.loaded'), 'success');
            }
        });
        
        resetBtn.addEventListener('click', async function() {
            if (await window.EpubDialog.confirm({
                title: i18n.t('settings.reset'),
                message: i18n.t('settings.resetConfirm'),
                confirmText: i18n.t('settings.reset'),
                destructive: true
            })) {
                cssInput.value = '';
                localStorage.removeItem(key);
                apply('');
                var d = localStorage.getItem(defKey);
                if (d) {
                    cssInput.value = d;
                    apply(d);
                }
                showNotification(i18n.t('settings.resetDone'), 'info');
            }
        });
        
        previewBtn.addEventListener('click', function() {
            apply(cssInput.value);
            showNotification(i18n.t('settings.applied'), 'info');
        });
        
        load();
    }
    
    customCssFunc();
    
    if (!isPaginationMode) {
        setTimeout(function() {
            hideLoading();
        }, 500);
    }
    
    loadBookHomeToc();
    
    var bookTocTree = null;

    function loadBookHomeToc() {
        var list = document.getElementById('bookHomeTocList');
        var path = window.location.pathname;
        var hash = path.split('/book/')[1].split('/')[0];
        var url = window.EpubBrowserURL.publicPath('/book/' + hash + '/toc.json');
        
        requestBookContent(url, function(text) {
            var data;
            try { data = JSON.parse(text); } catch (_) { return false; }
            if (!Array.isArray(data)) return false;
            var pdfNavigation = Boolean(window.EpubPDFConfig);
            var pageCount = data.length;
            data = window.EpubReaderLayout.bookNavigationEntries(data, pdfNavigation);
            list.innerHTML = '';
            if (pdfNavigation && !data.length) {
                var empty = document.createElement('li');
                empty.className = 'pdf-toc-empty';
                empty.innerHTML = '<p data-i18n="pdf.noContents"></p><form class="pdf-toc-jump">' +
                    '<input type="number" min="1" required inputmode="numeric" data-i18n-placeholder="pdf.goToPage" data-i18n-aria-label="pdf.goToPage">' +
                    '<button type="submit" data-i18n="reader.jump"></button></form>';
                empty.querySelector('input').max = pageCount;
                empty.querySelector('form').onsubmit = function(event) {
                    event.preventDefault();
                    var page = Number(empty.querySelector('input').value);
                    if (page >= 1 && page <= pageCount && Math.floor(page) === page) {
                        navigateReaderChapter(window.EpubBrowserURL.publicPath('/book/' + hash + '/chapter_' + (page - 1) + '.html'), { history: true });
                    }
                };
                list.appendChild(empty);
                i18n.translateDocument(list);
            }
            var locator = document.getElementById('bookHomeLocateCurrent');
            if (locator) locator.disabled = pdfNavigation && !data.length;
            for (var i = 0; i < data.length; i++) {
                var item = data[i];
                var li = document.createElement('li');
                var depth = Math.max(0, Number(item.level) || 0);
                li.className = 'toc-item toc-level-' + Math.min(depth, 3);
                li.setAttribute('data-toc-level', depth);
                li.style.setProperty('--toc-depth', depth);
                if (item.kind === 'section') {
                    li.classList.add('toc-section');
                    var sectionTitle = document.createElement('span');
                    sectionTitle.className = 'chapter-section-title';
                    sectionTitle.textContent = item.title;
                    li.appendChild(sectionTitle);
                    list.appendChild(li);
                    continue;
                }
                li.setAttribute('data-chapter-index', item.chapter_index);
                var a = document.createElement('a');
                var href = window.EpubBrowserURL.publicPath('/book/' + hash + '/' + item.chapter_file);
                if (item.anchor) href += '#' + item.anchor;
                a.href = href;
                a.setAttribute('data-chapter-index', item.chapter_index);
                var title = document.createElement('span');
                title.className = 'chapter-title';
                var presentation = window.EpubReaderLayout.chapterNavigationPresentation(
                    item, Boolean(window.EpubPDFConfig), i18n.t.bind(i18n)
                );
                title.textContent = presentation.title;
                a.appendChild(title);
                if (pdfNavigation) {
                    var pageLabel = document.createElement('span');
                    pageLabel.className = 'pdf-toc-page';
                    pageLabel.setAttribute('data-i18n', 'pdf.page');
                    pageLabel.setAttribute('data-i18n-params', JSON.stringify({number: item.page_label}));
                    pageLabel.textContent = i18n.t('pdf.page', {number: item.page_label});
                    a.appendChild(pageLabel);
                }
                if (presentation.outlineLabels.length) {
                    var outlineLabels = document.createElement('span');
                    outlineLabels.className = 'chapter-outline-labels';
                    outlineLabels.textContent = presentation.outlineLabels.join(' · ');
                    a.appendChild(outlineLabels);
                }
                a.addEventListener('click', function(e) {
                    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                    var navigated = navigateReaderChapter(this.href, { history: true, link: this });
                    if (navigated) e.preventDefault();
                });
                li.appendChild(a);
                list.appendChild(li);
            }
            bookTocTree = window.EpubReaderLayout.initBookTocTree(list, {
                bookId: hash,
                storage: localStorage,
                label: i18n.t('reader.toggleTocSection'),
                bulkToggle: document.getElementById('bookTocToggleAll'),
                iconOnly: true,
                translate: function(key) { return i18n.t(key); }
            });
            // ai-reading-hub may have loaded before this asynchronous TOC.
            // Notify it explicitly as well as allowing its observer fallback.
            if (window.EpubBrowserAIReadingHub && window.EpubBrowserAIReadingHub.refreshChapterIndicators) {
                window.EpubBrowserAIReadingHub.refreshChapterIndicators(list);
            }
            document.dispatchEvent(new CustomEvent('epub-browser:chapter-toc-loaded', { detail: { container: list } }));
            setBookTocActiveChapter(visibleChapterIndex, true);
        }, function() {
            list.innerHTML = '<li class="toc-item"></li>';
            list.firstChild.textContent = i18n.t('reader.tocLoadFailed');
        });
    }

    function setBookTocActiveChapter(index, keepVisible, focusLink) {
        var list = document.getElementById('bookHomeTocList');
        if (!list) return;
        var candidates = list.querySelectorAll('.toc-item[data-chapter-index="' + index + '"]');
        var active = candidates[0];
        var locationTarget = chapterTargetFromUrl(window.location.href);
        if (locationTarget && locationTarget.index === Number(index) && window.location.hash) {
            var anchor = decodeChapterFragment(window.location.hash);
            var activeDepth = -1;
            for (var i = 0; i < candidates.length; i++) {
                var link = candidates[i].querySelector('a');
                var depth = Number(candidates[i].getAttribute('data-toc-level')) || 0;
                if (link && decodeChapterFragment(link.hash) === anchor && depth >= activeDepth) {
                    active = candidates[i];
                    activeDepth = depth;
                }
            }
        }
        if (window.EpubPDFConfig) {
            // Outline entries describe a range until the next outline marker.
            var pdfEntries = list.querySelectorAll('.toc-item[data-chapter-index]');
            active = pdfEntries[0];
            for (var p = 0; p < pdfEntries.length; p++) {
                if (Number(pdfEntries[p].getAttribute('data-chapter-index')) <= Number(index)) active = pdfEntries[p];
            }
        }
        if (!active) return;
        list.querySelectorAll('.toc-item.active').forEach(function(item) {
            item.classList.remove('active');
            var link = item.querySelector('a');
            if (link) link.removeAttribute('aria-current');
        });
        if (keepVisible !== false && bookTocTree) bookTocTree.reveal(active);
        active.classList.add('active');
        var activeLink = active.querySelector('a');
        if (activeLink) {
            activeLink.setAttribute('aria-current', 'location');
        }
        if (keepVisible !== false) {
            var itemTop = active.offsetTop;
            var itemBottom = itemTop + active.offsetHeight;
            if (itemTop < list.scrollTop || itemBottom > list.scrollTop + list.clientHeight) {
                list.scrollTop = Math.max(0, itemTop - list.clientHeight / 2);
            }
        }
        if (focusLink && activeLink && typeof activeLink.focus === 'function') {
            try {
                activeLink.focus({ preventScroll: true });
            } catch (error) {
                activeLink.focus();
            }
        }
    }
    
    function prepareChapterCodeBlocks(root) {
        var pres = (root || document).querySelectorAll('pre');
        for (var i = 0; i < pres.length; i++) {
            var p = pres[i];
            var codeKids = [];
            for (var j = 0; j < p.children.length; j++) {
                if (p.children[j].tagName === 'CODE') {
                    codeKids.push(p.children[j]);
                }
            }
            if (codeKids.length > 1) {
                // Some publishers (e.g. O'Reilly) already tokenise a single
                // listing into many inline <code> elements, each carrying its
                // own syntax class and colour supplied by the book's CSS.
                // Keep those tokens (so the original colours survive), mark
                // the block so it is excluded from highlight.js, and let the
                // stylesheet render the tokens inline as one continuous block
                // instead of one block per <code>.
                p.classList.add('eb-tokenized');
            }
            if (p.children.length === 0) {
                var c = document.createElement('code');
                c.innerHTML = p.innerHTML;
                p.innerHTML = '';
                p.appendChild(c);
            }
        }
    }

    var highlightLoading;
    function highlightCodeBlocks(root) {
        var blocks = root.querySelectorAll('pre:not(.eb-tokenized) > code:not([data-highlighted])');
        if (!blocks.length) return;
        function paint() {
            blocks.forEach(function(block) {
                if (block.isConnected && !block.dataset.highlighted) window.hljs.highlightElement(block);
            });
        }
        if (window.hljs) {
            paint();
            return;
        }
        if (!content.dataset.highlightScript) return;
        if (!highlightLoading) {
            ['light', 'dark'].forEach(function(theme) {
                var id = 'code-' + theme;
                if (document.getElementById(id)) return;
                var stylesheet = document.createElement('link');
                stylesheet.id = id;
                stylesheet.rel = 'stylesheet';
                stylesheet.disabled = (theme === 'dark') !== document.documentElement.classList.contains('dark-mode');
                stylesheet.href = theme === 'dark' ? content.dataset.highlightDark : content.dataset.highlightLight;
                document.head.appendChild(stylesheet);
            });
            highlightLoading = new Promise(function(resolve, reject) {
                var script = document.createElement('script');
                script.src = content.dataset.highlightScript;
                script.onload = resolve;
                script.onerror = function() {
                    script.remove();
                    highlightLoading = null;
                    reject();
                };
                document.head.appendChild(script);
            });
        }
        highlightLoading.then(paint).catch(function() {
            // Keep the original code readable when the optional renderer fails.
        });
    }

    prepareChapterCodeBlocks(content);
    highlightCodeBlocks(content);
    
    function wrapAllElements(name, wrapper, root) {
        var list = (root || document).querySelectorAll(name);
        var wrapName = name + '-wrapper';
        var count = 0;
        for (var i = 0; i < list.length; i++) {
            var el = list[i];
            if (el.parentElement && el.parentElement.classList.contains(wrapName)) continue;
            var w = document.createElement(wrapper);
            w.className = wrapName;
            el.parentNode.insertBefore(w, el);
            w.appendChild(el);
            count++;
        }
        return count;
    }
    wrapAllElements('table', 'div');
    wrapAllElements('img', 'div');

    var readingProgressReporter = null;
    if (window.EpubReadingProgress && window.EpubReadingProgress.isServerMode()) {
        readingProgressReporter = new window.EpubReadingProgress.ChapterReporter(function(index, keepalive) {
            return window.EpubReadingProgress.request(
                'PUT', '/api/reading-progress/' + encodeURIComponent(book_hash), index, keepalive
            );
        });
    }

    function selectReadingChapter(index) {
        if (readingProgressReporter && !isNaN(index)) readingProgressReporter.select(index);
    }

    var readKey = "eb_ci_" + chapter_index;
    if (window.location.hash !== '') readKey += window.location.hash;
    localStorage.setItem(book_hash, readKey);
    selectReadingChapter(parseInt(chapter_index, 10));

    if (window.initTheme) window.initTheme();
    
    var progressBar = document.getElementById('progressBar');
    
    var progressScrollPending = false;
    function scheduleProgressUpdate() {
        if (progressScrollPending) return;
        progressScrollPending = true;
        window.requestAnimationFrame(function() {
            progressScrollPending = false;
        var wh = window.innerHeight;
        var dh = document.documentElement.scrollHeight - wh;
        var st = window.pageYOffset || document.documentElement.scrollTop;
        var pct = (st/dh)*100;
        if (!document.body.classList.contains('pagination-mode')) {
            progressBar.style.width = pct + '%';
        }
        if (!document.body.classList.contains('pagination-mode')) {
            // 连续滚动模式下不保存滚动进度（章节位置通过 URL 记录）
            if (!isContinuousScroll) {
                var k = getStorageKey("scroll");
                localStorage.setItem(k, window.scrollY);
            }
        }
        updateTocHighlight();
        if (isContinuousScroll) {
            updateContinuousReadingChapter();
            updateContinuousLoaders();
        }

        // 连续滚动模式：检测是否滚动到底部或顶部
        if (isContinuousScroll && !isLoadingChapter && !isPaginationMode) {
            var contentBottom = content.getBoundingClientRect().bottom + window.scrollY;
            var scrollBottom = contentBottom - (st + wh);
            // 距离底部 300px 时预加载下一章
            if (scrollBottom < 300) {
                loadNextChapter();
            }
            // 跟踪用户向下滚过的最远位置
            if (st > maxScrollTopSoFar) {
                maxScrollTopSoFar = st;
            }
            // 只有用户已经向下滚过至少 300px 后再回滚到顶部附近，才加载上一章
            // 避免刚进入页面时轻微滚动就触发 loadPrevChapter 导致位置跳变
            if (!isLoadingChapter && st < 100 && maxScrollTopSoFar >= 300) {
                loadPrevChapter();
            }
        }
        });
    }
    window.addEventListener('scroll', scheduleProgressUpdate, { passive: true });

    window.addEventListener('pagehide', function() {
        if (readingProgressReporter) readingProgressReporter.flush(true);
    });
    
    var bookHomeToggle = document.getElementById('bookHomeToggle');
    var tocFloating = document.getElementById('tocFloating');
    var bookHomeFloating = document.getElementById('bookHomeFloating');
    var mobileBookHomeBtn = document.getElementById('mobileBookHomeBtn');
    var bookHomeClose = document.getElementById('bookHomeClose');
    var bookHomeLocateCurrent = document.getElementById('bookHomeLocateCurrent');
    var tocList = document.getElementById('tocList');
    var readerDrawerBackdrop = document.getElementById('readerDrawerBackdrop');
    var readerDrawerOpener = null;
    var readerDrawerEntries = [];
    
    generateToc();
    
    function tocFloatingScrolling(force) {
        var list = document.getElementById('tocList');
        if (!list) return;
        var active = list.querySelector('li.active');
        if (!active) {
            if (force) list.scrollTop = 0;
            return;
        }
        // Follow the reading position like the book contents drawer: only pull
        // the list back when the active section is out of view, so a reader can
        // browse the chapter contents manually until the locate button is used.
        var itemTop = active.offsetTop;
        var itemBottom = itemTop + active.offsetHeight;
        if (force || itemTop < list.scrollTop || itemBottom > list.scrollTop + list.clientHeight) {
            list.scrollTop = Math.max(0, itemTop - list.clientHeight / 2);
        }
    }

    function bookHomeFloatingScrolling() {
        setBookTocActiveChapter(visibleChapterIndex, true);
    }

    function isPersistentBookDrawer(panel) {
        return panel === bookHomeFloating &&
            document.body.classList.contains('desktop-chapter-sidebar');
    }

    function registerReaderDrawer(options) {
        options = options || {};
        if (!options.panel || !options.toggle) return null;
        var entry = {
            panel: options.panel,
            toggle: options.toggle,
            mobileToggle: options.mobileToggle || null,
            afterOpen: options.afterOpen || function() {},
            onClose: options.onClose || function() {}
        };
        readerDrawerEntries.push(entry);
        return {
            open: function(opener) {
                openReaderDrawer(entry.panel, entry.toggle, entry.mobileToggle, entry.afterOpen, opener || entry.toggle);
            },
            close: function(restoreFocus) {
                closeReaderDrawers(restoreFocus);
            }
        };
    }

    registerReaderDrawer({
        panel: bookHomeFloating,
        toggle: bookHomeToggle,
        mobileToggle: mobileBookHomeBtn,
        afterOpen: bookHomeFloatingScrolling
    });

    function closeReaderDrawers(restoreFocus) {
        readerDrawerEntries.forEach(function(entry) {
            var wasActive = entry.panel.classList.contains('active');
            entry.panel.classList.remove('active');
            entry.panel.setAttribute('aria-hidden', isPersistentBookDrawer(entry.panel) ? 'false' : 'true');
            if (wasActive) entry.onClose();
        });
        readerDrawerEntries.forEach(function(entry) {
            entry.toggle.setAttribute('aria-expanded', 'false');
        });
        readerDrawerEntries.forEach(function(entry) {
            if (entry.mobileToggle) entry.mobileToggle.classList.remove('active');
        });
        document.body.classList.remove('reader-drawer-open');
        readerDrawerBackdrop.classList.remove('is-active');
        readerDrawerBackdrop.setAttribute('aria-hidden', 'true');
        if (restoreFocus && readerDrawerOpener) readerDrawerOpener.focus();
        readerDrawerOpener = null;
    }

    function openReaderDrawer(panel, toggle, mobileToggle, afterOpen, opener) {
        if ((toggle && toggle.disabled) || (opener && opener.disabled)) return;
        if (isPersistentBookDrawer(panel)) {
            afterOpen();
            return;
        }
        if (panel.classList.contains('active')) {
            closeReaderDrawers(true);
            return;
        }
        closeReaderDrawers(false);
        readerDrawerOpener = opener || toggle;
        panel.classList.add('active');
        panel.setAttribute('aria-hidden', 'false');
        toggle.setAttribute('aria-expanded', 'true');
        if (mobileToggle) mobileToggle.classList.add('active');
        document.body.classList.add('reader-drawer-open');
        readerDrawerBackdrop.classList.add('is-active');
        readerDrawerBackdrop.setAttribute('aria-hidden', 'false');
        afterOpen();
        window.requestAnimationFrame(function() {
            var closeButton = panel.querySelector('.toc-close');
            if (closeButton) closeButton.focus();
        });
    }

    if (window.EpubReaderLayout) {
        syncChapterOutlineVisibility();
    }

    function syncChapterOutlineVisibility() {
        if (!window.EpubReaderLayout) return;
        window.EpubReaderLayout.syncChapterTocAvailability(document,isContinuousScroll,Boolean(window.EpubPDFConfig));
        window.dispatchEvent(new CustomEvent('epub:reader-outline-availability'));
    }

    bookHomeToggle.addEventListener('click', function() {
        openReaderDrawer(bookHomeFloating, bookHomeToggle, mobileBookHomeBtn, bookHomeFloatingScrolling, bookHomeToggle);
    });
    mobileBookHomeBtn.addEventListener('click', function() {
        openReaderDrawer(bookHomeFloating, bookHomeToggle, mobileBookHomeBtn, bookHomeFloatingScrolling, mobileBookHomeBtn);
    });
    bookHomeClose.addEventListener('click', function() {
        closeReaderDrawers(true);
    });
    if (bookHomeLocateCurrent) {
        bookHomeLocateCurrent.addEventListener('click', function() {
            if (!tocFloating.hidden) updateTocHighlight(true);
            else setBookTocActiveChapter(visibleChapterIndex, true, true);
        });
    }
    readerDrawerBackdrop.addEventListener('click', function() {
        closeReaderDrawers(true);
    });
    document.addEventListener('keydown', function(event) {
        if (event.key === 'Escape' && document.body.classList.contains('reader-drawer-open')) {
            closeReaderDrawers(true);
        }
    });
    window.EpubReaderDrawers = {
        register: registerReaderDrawer,
        close: closeReaderDrawers
    };
    if (typeof window.CustomEvent === 'function') {
        window.dispatchEvent(new CustomEvent('epub-browser:reader-drawers-ready'));
    }
    
    function outlineTopInset() {
        var inset=16, canvas=content.getBoundingClientRect();
        document.querySelectorAll('.app-header,.reader-toolbar').forEach(function(bar){
            if(!bar.getClientRects().length)return;
            var position=window.getComputedStyle(bar).position;
            if(position!=='fixed' && position!=='sticky')return;
            var rect=bar.getBoundingClientRect();
            if(rect.top<=inset && rect.bottom>0 && rect.right>canvas.left && rect.left<canvas.right) {
                inset=Math.max(inset,rect.bottom+12);
            }
        });
        return inset;
    }
    function outlinePageFor(heading) {
        return Math.floor((heading.getBoundingClientRect().left-content.getBoundingClientRect().left+content.scrollLeft)/pageWidth);
    }
    function revealOutlineHeading(heading) {
        closeReaderDrawers(false);
        window.requestAnimationFrame(function(){
            content.setAttribute('tabindex','-1');content.focus({preventScroll:true});
            if(isPaginationMode)showPage(outlinePageFor(heading),true);
            else {
                var align=function(){window.scrollTo({top:Math.max(0,window.scrollY+heading.getBoundingClientRect().top-outlineTopInset()),behavior:'instant'});};
                align();
                window.requestAnimationFrame(function(){align();updateTocHighlight();});
            }
            updateTocHighlight();
        });
    }

    function generateToc() {
        var c = document.getElementById('eb-content');
        var heads = c.querySelectorAll('h2, h3, h4');
        tocList.innerHTML = '';
        if (heads.length === 0) {
            var empty=document.createElement('li');empty.className='outline-empty';
            ['outlineEmpty','outlineEmptyHelp'].forEach(function(key){
                var line=document.createElement('p'), translationKey='bookmarks.'+key;
                line.setAttribute('data-i18n',translationKey);
                line.textContent=i18n.t(translationKey);empty.appendChild(line);
            });
            tocList.appendChild(empty);
            window.dispatchEvent(new CustomEvent('epub:reader-outline-content'));

            return;
        }
        for (var i = 0; i < heads.length; i++) {
            var h = heads[i];
            if (!h.id) h.id = 'heading-' + i;
            var li = document.createElement('li');
            var level = h.tagName.charAt(1);
            li.className = 'toc-item toc-level-' + (level-1);
            var a = document.createElement('a');
            a.href = '#' + h.id;
            a.textContent = h.textContent;
            a.addEventListener('click', function(e) {
                e.preventDefault();
                var t = document.getElementById(this.hash.substring(1));
                if (!t) return;
                revealOutlineHeading(t);
            });
            li.appendChild(a);
            tocList.appendChild(li);
        }
        window.dispatchEvent(new CustomEvent('epub:reader-outline-content'));
    }
    
    function updateTocHighlight(focusLink) {
        var c = document.getElementById('eb-content');
        if (!c) return;
        var heads = c.querySelectorAll('h2, h3, h4');
        var items = document.querySelectorAll('#tocFloating .toc-item');
        var id = '';
        if (isPaginationMode) {
            if (pageWidth > 0) {
                for (var p = 0; p < heads.length; p++) {
                    if (outlinePageFor(heads[p]) <= currentPage) {
                        id = heads[p].id;
                    } else {
                        break;
                    }
                }
            }
        } else {
            var pos = outlineTopInset() + 2;
            for (var i = heads.length-1; i >=0; i--) {
                var h = heads[i];
                if (h.getBoundingClientRect().top <= pos) {
                    id = h.id;
                    break;
                }
            }
        }
        items.forEach(function(it) { it.classList.remove('active'); });
        items.forEach(function(it) {
            var a = it.querySelector('a');
            if (a && a.getAttribute('href') === '#' + id) {
                it.classList.add('active');
                if (focusLink) a.focus();
            }
        });
        tocFloatingScrolling(Boolean(focusLink));
    }
    
    var scrollTopBtn = document.getElementById('scrollToTopBtn');
    var mobileTopBtn = document.getElementById('mobileTopBtn');
    var bookHomeShortcut = document.getElementById('bookHomeShortcut');
    var mobileBookHomeShortcut = document.getElementById('mobileBookHomeShortcut');
    if (scrollTopBtn) {
        scrollTopBtn.addEventListener('click', function() {
            window.scrollTo(0,0);
        });
    }
    function updateScrollToTopVisibility() {
        // Continuous-scroll setup runs before this block is reached. Resolve
        // lazily so its first visibility update cannot abort reader startup.
        if (!scrollTopBtn) scrollTopBtn = document.getElementById('scrollToTopBtn');
        if (!bookHomeShortcut) bookHomeShortcut = document.getElementById('bookHomeShortcut');
        if (!mobileBookHomeShortcut) mobileBookHomeShortcut = document.getElementById('mobileBookHomeShortcut');
        if (!mobileTopBtn) mobileTopBtn = document.getElementById('mobileTopBtn');
        var scrollTop = window.pageYOffset || document.documentElement.scrollTop || 0;
        var threshold = Math.max(320, (window.innerHeight || 0) * 0.75);
        var visible = scrollTop > threshold && !document.body.classList.contains('pagination-mode') && !isContinuousScroll;
        if (bookHomeShortcut) bookHomeShortcut.classList.toggle('is-visible', visible);
        var mobileState = window.EpubReaderLayout.mobileToolbarShortcutState(
            keepMobileToolbarVisible, scrollTop, threshold, isPaginationMode, isContinuousScroll
        );
        document.body.classList.toggle('mobile-toolbar-fixed', keepMobileToolbarVisible);
        if (mobileBookHomeShortcut) mobileBookHomeShortcut.classList.toggle('is-visible', mobileState.visible);
        if (mobileTopBtn) {
            mobileTopBtn.classList.toggle('is-visible', mobileState.visible);
            mobileTopBtn.disabled = mobileState.topDisabled;
            mobileTopBtn.setAttribute('aria-disabled', mobileState.topDisabled ? 'true' : 'false');
        }
        if (visible) {
            if (scrollTopBtn) scrollTopBtn.classList.add('is-visible');
        } else {
            if (scrollTopBtn) scrollTopBtn.classList.remove('is-visible');
        }
    }
    var scrollToTopVisibilityPending = false;
    function scheduleScrollToTopVisibility() {
        if (scrollToTopVisibilityPending) return;
        scrollToTopVisibilityPending = true;
        window.requestAnimationFrame(function() {
            scrollToTopVisibilityPending = false;
            updateScrollToTopVisibility();
        });
    }
    window.addEventListener('scroll', scheduleScrollToTopVisibility, { passive: true });
    updateScrollToTopVisibility();
    if (mobileTopBtn) {
        mobileTopBtn.addEventListener('click', function() {
            window.scrollTo(0,0);
        });
    }
    
    var mobileControls = document.querySelector('.mobile-controls');
    var mobileToolbarController = window.EpubReaderLayout.createMobileToolbarController({
        alwaysVisible: keepMobileToolbarVisible || isPaginationMode,
        scrollTop: window.pageYOffset || document.documentElement.scrollTop,
        render: function(visible) {
            if (mobileControls) mobileControls.style.transform = visible ? 'translateY(0)' : 'translateY(100%)';
        }
    });
    if (!isPaginationMode) {
        var mobileControlsScrollPending = false;
        function scheduleMobileControlsVisibility() {
            if (mobileControlsScrollPending) return;
            mobileControlsScrollPending = true;
            window.requestAnimationFrame(function() {
                mobileControlsScrollPending = false;
                mobileToolbarController.onScroll(window.pageYOffset || document.documentElement.scrollTop);
            });
        }
        window.addEventListener('scroll', scheduleMobileControlsVisibility, { passive: true });
    }

    // Optional image enhancement must not abort reader/navigation startup.
    if (typeof Fancybox !== 'undefined') Fancybox.bind('#eb-content img', {});

    if (window.EpubMobileToolbar) {
        window.EpubMobileToolbar.init({
            document: document, toolbar: mobileControls, storage: localStorage,
            i18n: i18n, Sortable: window.Sortable, pdf: Boolean(window.EpubPDFConfig)
        });
    }

    var settingsControlBtn = document.getElementById('settingsControlBtn');
    var mobileSettingsBtn = document.getElementById('mobileSettingsBtn');
    var settingsModal = document.getElementById('settingsModal');
    var settingsOverlay = document.getElementById('settingsOverlay');
    var settingsCloseBtn = document.getElementById('settingsCloseBtn');
    var fontFamilySelect = document.getElementById('fontFamilySelect');
    var customFontInput = document.getElementById('customFontInput');
    var applyFontSettings = document.getElementById('applyFontSettings');
    var settingsTabs = document.querySelectorAll('.settings-tab');
    var settingsOpener = null;

    fontFamilySelect.addEventListener('change', function() {
        if (this.value === 'custom') {
            customFontInput.style.display = 'flex';
        } else {
            customFontInput.style.display = 'none';
            updateFontFamily(this.value, null);
            localStorage.setItem('font_family', this.value);
        }
    });

    applyFontSettings.addEventListener('click', function() {
        var custom = document.getElementById('customFontFamily');
        var f = custom.value ? "'" + custom.value + "', sans-serif" : "system-ui, -apple-system, sans-serif";
        if (f === "system-ui, -apple-system, sans-serif") {
            updateFontFamily(f, null);
            localStorage.setItem('font_family', f);
            localStorage.removeItem('font_family_input');
        } else {
            updateFontFamily("custom", f);
            localStorage.setItem('font_family', "custom");
            localStorage.setItem('font_family_input', f);
        }
    });
    
    function showSettingsModal(opener) {
        closeReaderDrawers(false);
        syncPdfZoomControls();
        settingsOpener = opener;
        settingsModal.classList.add('show');
        settingsModal.setAttribute('aria-hidden', 'false');
        settingsOverlay.classList.add('show');
        settingsOverlay.setAttribute('aria-hidden', 'false');
        settingsControlBtn.setAttribute('aria-expanded', 'true');
        mobileSettingsBtn.setAttribute('aria-expanded', 'true');
        document.body.classList.add('reader-drawer-open');
        window.requestAnimationFrame(function() {
            settingsCloseBtn.focus();
        });
    }

    function hideSettingsModal(restoreFocus) {
        settingsModal.classList.remove('show');
        settingsModal.setAttribute('aria-hidden', 'true');
        settingsOverlay.classList.remove('show');
        settingsOverlay.setAttribute('aria-hidden', 'true');
        settingsControlBtn.setAttribute('aria-expanded', 'false');
        mobileSettingsBtn.setAttribute('aria-expanded', 'false');
        document.body.classList.remove('reader-drawer-open');
        if (restoreFocus && settingsOpener) settingsOpener.focus();
        settingsOpener = null;
    }

    settingsControlBtn.addEventListener('click', function() {
        showSettingsModal(settingsControlBtn);
    });
    mobileSettingsBtn.addEventListener('click', function() {
        showSettingsModal(mobileSettingsBtn);
    });

    settingsOverlay.addEventListener('click', function() {
        hideSettingsModal(true);
    });

    settingsCloseBtn.addEventListener('click', function() {
        hideSettingsModal(true);
    });

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape' && settingsModal.classList.contains('show')) {
            hideSettingsModal(true);
        }
    });

    settingsTabs.forEach(function(tab) {
        tab.addEventListener('click', function() {
            var tabId = this.getAttribute('data-tab');
            
            settingsTabs.forEach(function(t) {
                t.classList.remove('active');
            });
            this.classList.add('active');
            
            document.querySelectorAll('.settings-tab-panel').forEach(function(panel) {
                panel.classList.remove('active');
            });
            document.getElementById(tabId + '-tab').classList.add('active');
        });
    });

    function updateFontSize(size) {
        if (!fontSizeSlider) return;
        if (!fontSizes[Number(size) - 1]) size = fontSizeSlider.defaultValue;
        fontSizeSlider.value = size;
        // EPUB body/html/:root rules are scoped onto this same element.
        // The reader owns its base size, including when those rules use !important.
        content.style.setProperty('font-size', fontSizes[Number(size) - 1] + 'rem', 'important');
        document.dispatchEvent(new CustomEvent('epub:reader-typography-change'));
    }

    function updatePageWidth(preset, reflowPagination) {
        if (!window.EpubReaderLayout) return;
        if (window.EpubPDFConfig) {
            syncPdfZoomControls();
            return;
        }
        pageWidthPreset = window.EpubReaderLayout.applyPageWidth(
            document.documentElement,
            preset
        );
        var labels = {
            '1': 'settings.pageWidthNarrow',
            '2': 'settings.pageWidthComfortable',
            '3': 'settings.pageWidthWide',
            '4': 'settings.pageWidthExtraWide'
        };
        var translatedLabel = i18n.t(labels[pageWidthPreset]);
        var slider = document.getElementById('pageWidthSlider');
        if (slider) {
            slider.value = pageWidthPreset;
            slider.setAttribute('aria-valuetext', translatedLabel);
        }
        if (
            reflowPagination && window.EpubPDFConfig && window.EpubPDFChapter &&
            typeof window.EpubPDFChapter.setPageWidthPreset === 'function'
        ) {
            window.EpubPDFChapter.setPageWidthPreset(pageWidthPreset);
        }
        if (reflowPagination && isPaginationMode) {
            window.requestAnimationFrame(function() {
                calculateTotalPages();
                showPage(Math.min(currentPage, totalPages - 1));
            });
        }
    }

    function normalizePdfZoomPercent(value) {
        return Math.max(25, Math.min(400, Math.round(Number(value) || 100)));
    }

    function syncPdfZoomControls(value) {
        if (!window.EpubPDFConfig) return false;
        var adapter = window.EpubPDFChapter;
        var percent = value;
        if (percent === undefined && adapter && typeof adapter.getZoomPercent === 'function') {
            percent = adapter.getZoomPercent();
        }
        percent = normalizePdfZoomPercent(percent);
        var slider = document.getElementById('pageWidthSlider');
        var input = document.getElementById('pageWidthValue');
        if (slider) {
            slider.value = String(percent);
            slider.setAttribute('aria-valuetext', percent + '%');
        }
        if (input) input.value = String(percent);
        return true;
    }

    function applyPdfZoomPercent(value) {
        var percent = normalizePdfZoomPercent(value);
        syncPdfZoomControls(percent);
        var adapter = window.EpubPDFChapter;
        if (!adapter || typeof adapter.setZoomPercent !== 'function') return;
        var refresh = adapter.setZoomPercent(percent);
        if (refresh && typeof refresh.catch === 'function') refresh.catch(function() {});
    }

    if (fontSizeSlider) {
        var fontPaginationFrame = null;
        fontSizeSlider.addEventListener('input', function() {
            var s = this.value;
            fontSize = s;
            setReadingPreference('font_size', s);
            updateFontSize(s);
            if (isPaginationMode && totalPages && fontPaginationFrame === null) {
                fontPaginationFrame = window.requestAnimationFrame(function() {
                    fontPaginationFrame = null;
                    var progress = totalPages > 1 ? currentPage / (totalPages - 1) : 0;
                    calculateTotalPages();
                    showPage(Math.round(progress * (totalPages - 1)));
                });
            }
        });
    }

    var textAlignmentSelect = document.getElementById('textAlignmentSelect');
    if (textAlignmentSelect) {
        textAlignmentSelect.addEventListener('change', function() {
            if (isPaginationMode && totalPages) {
                var progress = totalPages > 1 ? currentPage / (totalPages - 1) : 0;
                calculateTotalPages();
                showPage(Math.round(progress * (totalPages - 1)));
            }
        });
    }

    var pageWidthSlider = document.getElementById('pageWidthSlider');
    if (pageWidthSlider) {
        pageWidthSlider.addEventListener('input', function() {
            if (window.EpubPDFConfig) {
                syncPdfZoomControls(this.value);
                return;
            }
            pageWidthPreset = window.EpubReaderLayout.normalizePageWidth(this.value);
            setReadingPreference('page_width', pageWidthPreset);
            if (!window.epubBrowserCache) window.epubBrowserCache = {};
            window.epubBrowserCache.page_width = pageWidthPreset;
            updatePageWidth(pageWidthPreset, true);
            applyDesktopChapterSidebar();
        });
        if (window.EpubPDFConfig) {
            pageWidthSlider.addEventListener('change', function() {
                applyPdfZoomPercent(this.value);
            });
        }
    }

    var pageWidthValue = document.getElementById('pageWidthValue');
    if (pageWidthValue) {
        pageWidthValue.addEventListener('change', function() {
            applyPdfZoomPercent(this.value);
        });
    }
    
    window.addEventListener('load', function() {
        document.body.focus();
    });

    function bookshelfSupport() {
        if (!initializeChapterBookshelf()) {
            setTimeout(bookshelfSupport, 100);
        }
    }

    bookshelfSupport();
    
    // Initialize annotation module
    function requestedAnnotationId() {
        var match = window.location.search.match(/[?&]annotation=([^&]*)/);
        return match ? decodeURIComponent(match[1].replace(/\+/g, ' ')) : '';
    }
    var pendingAnnotationId = requestedAnnotationId();
    function focusRequestedAnnotation(showWarning) {
        if (!pendingAnnotationId || !window.AnnotationModule) return Promise.resolve(false);
        var annotationId = pendingAnnotationId;
        var focusOptions = window.EpubPDFConfig ? {
            waitForContentReady: true,
            chapterIndex: parseInt(chapter_index, 10)
        } : undefined;
        return window.AnnotationModule.focusAnnotation(annotationId, focusOptions).then(function(found) {
            if (found) {
                pendingAnnotationId = '';
            } else if (showWarning) {
                showNotification(i18n.t('reader.annotationNotFound'), 'warning');
            }
            return found;
        });
    }
    function refreshContinuousAnnotations() {
        if (!window.AnnotationModule || !window.AnnotationModule.initialized) return Promise.resolve();
        return window.AnnotationModule.refresh().then(function() {
            return focusRequestedAnnotation(false);
        });
    }
    function initAnnotationModule() {
        if (window.EpubBrowserAnonymous) return;
        if (window.AnnotationModule) {
            window.AnnotationModule.init({
                bookHash: book_hash,
                chapterIndex: parseInt(chapter_index, 10)
            }).then(function() {
                return focusRequestedAnnotation(!isContinuousScroll);
            }).catch(function() {
                if (pendingAnnotationId && !isContinuousScroll) {
                    showNotification(i18n.t('reader.annotationLoadFailed'), 'warning');
                }
            });
        } else {
            // Wait for annotation.js to load
            setTimeout(initAnnotationModule, 100);
        }
    }
    initAnnotationModule();

    // ==================== 连续滚动模式 ====================

    function initContinuousScroll() {
        document.body.classList.add('continuous-scroll-mode');
        updateScrollToTopVisibility();
        // 标记当前章节已加载
        var currentIdx = parseInt(chapter_index, 10);
        var initialSection = document.createElement('section');
        initialSection.className = 'continuous-chapter';
        initialSection.setAttribute('data-chapter-index', currentIdx);
        initialSection.setAttribute('data-chapter-title', content.getAttribute('data-chapter-title') || '');
        while (content.firstChild) initialSection.appendChild(content.firstChild);
        content.appendChild(initialSection);
        loadedChapters[currentIdx] = true;
        continuousChapterWindow = new EpubChapterWindow(currentIdx, 5);
        syncContinuousNavigation(currentIdx);
        loadNextChapter();
        setTimeout(function() {
            if (!isLoadingChapter && Object.keys(loadedChapters).length === 1) loadNextChapter();
        }, 2000);
    }

    function abortContinuousChapterLoad() {
        activeContinuousChapterRequest += 1;
        if (continuousChapterXhr) continuousChapterXhr.abort();
        continuousChapterXhr = null;
        isLoadingChapter = false;
        var loaders = content.querySelectorAll('.continuous-scroll-loader');
        for (var i = 0; i < loaders.length; i++) loaders[i].remove();
    }

    function scrollToContinuousChapterTarget(target, chapterSection) {
        var requestId = activeReaderChapterRequest;
        window.requestAnimationFrame(function() {
            if (requestId !== activeReaderChapterRequest || !chapterSection.isConnected) return;
            var destination = chapterSection;
            if (target.hash) {
                var anchorId = decodeChapterFragment(target.hash);
                var anchors = chapterSection.querySelectorAll('[id]');
                for (var i = 0; i < anchors.length; i++) {
                    if (anchors[i].id === anchorId) {
                        destination = anchors[i];
                        break;
                    }
                }
            }
            var top = destination.getBoundingClientRect().top + window.scrollY - 80;
            window.scrollTo({top: Math.max(0, top), behavior: 'auto'});
            if (hasSearchFragment()) scheduleSearchLocate();
        });
    }

    function replaceContinuousChapterWindow(target, chapterContent, source) {
        abortContinuousChapterLoad();
        if (window.AnnotationModule && typeof window.AnnotationModule.closeTransient === 'function') {
            window.AnnotationModule.closeTransient();
        }
        dispatchChapterContentLifecycle('removed', content);
        while (content.firstChild) content.removeChild(content.firstChild);
        syncChapterContentAttributes(chapterContent);
        syncChapterNavigationLinks(source);
        var pageTitle = source.querySelector('title');
        if (pageTitle) document.title = pageTitle.textContent;
        chapter_index = String(target.index);
        visibleChapterIndex = target.index;
        pendingAnnotationId = requestedAnnotationId();
        syncChapterScopedControls(target.index);
        refreshPartialChapterCanvas(target.index);

        announceReadingSessionChapter(
            target.index,
            content.getAttribute('data-chapter-title') || ''
        );

        var chapterSection = document.createElement('section');
        chapterSection.className = 'continuous-chapter';
        chapterSection.setAttribute('data-chapter-index', target.index);
        chapterSection.setAttribute('data-chapter-title', content.getAttribute('data-chapter-title') || '');
        var childNodes = chapterContent.childNodes;
        for (var i = 0; i < childNodes.length; i++) {
            chapterSection.appendChild(childNodes[i].cloneNode(true));
        }
        content.appendChild(chapterSection);
        prepareChapterCodeBlocks(chapterSection);
        highlightCodeBlocks(chapterSection);
        dispatchChapterContentLifecycle('added', chapterSection);
        if (typeof Fancybox !== 'undefined') {
            if (typeof Fancybox !== 'undefined') Fancybox.bind('#eb-content img', {});
        }
        loadedChapters = {};
        loadedChapters[target.index] = true;
        continuousChapterWindow = new EpubChapterWindow(target.index, 5);
        maxScrollTopSoFar = 0;
        setBookTocActiveChapter(target.index, true);
        selectReadingChapter(target.index);
        localStorage.setItem(book_hash, 'eb_ci_' + target.index + (target.hash || ''));
        refreshChapterAnnotations(target, true);
        scrollToContinuousChapterTarget(target, chapterSection);
        loadNextChapter();
    }

    function ensureContinuousScrollBuffer() {
        if (!isContinuousScroll || isLoadingChapter) return;
        var contentBottom = content.getBoundingClientRect().bottom + window.scrollY;
        var needsMore = typeof EpubContinuousBuffer !== 'undefined'
            ? EpubContinuousBuffer.needsMoreContinuousContent(contentBottom, window.scrollY, window.innerHeight)
            : contentBottom - (window.scrollY + window.innerHeight) < window.innerHeight * 2;
        if (needsMore) {
            loadNextChapter();
        }
    }

    function pruneContinuousWindow(direction, index) {
        var change = continuousChapterWindow.add(index, direction);
        change.evicted.forEach(function(index) {
            var chapter = content.querySelector('.continuous-chapter[data-chapter-index="' + index + '"]');
            if (!chapter) return;
            dispatchChapterContentLifecycle('removed', chapter);
            chapter.remove();
            delete loadedChapters[index];
        });
    }
    
    function updateContinuousScrollUrl(chapterIdx) {
        var newUrl = window.EpubBrowserURL.publicPath('/book/' + book_hash + '/chapter_' + chapterIdx + '.html');
        if (window.location.pathname !== newUrl) {
            try {
                window.history.replaceState({chapterIndex: chapterIdx}, '', newUrl);
            } catch(e) {}
        }
    }

    function updateContinuousReadingChapter() {
        var elements = content.querySelectorAll('.continuous-chapter');
        var sections = [];
        for (var i = 0; i < elements.length; i++) {
            var bounds = elements[i].getBoundingClientRect();
            sections.push({
                index: parseInt(elements[i].getAttribute('data-chapter-index'), 10),
                top: bounds.top,
                bottom: bounds.bottom
            });
        }
        var currentIdx = window.EpubReadingProgress
            ? window.EpubReadingProgress.activeChapter(sections, window.innerHeight / 2)
            : NaN;
        if (isNaN(currentIdx)) return;
        if (currentIdx === visibleChapterIndex) return;
        visibleChapterIndex = currentIdx;
        syncContinuousNavigation(currentIdx);
        var currentSection = content.querySelector(
            '.continuous-chapter[data-chapter-index="' + currentIdx + '"]'
        );
        announceReadingSessionChapter(
            currentIdx,
            currentSection && currentSection.getAttribute('data-chapter-title') || ''
        );
        localStorage.setItem(book_hash, 'eb_ci_' + currentIdx);
        updateContinuousScrollUrl(currentIdx);
        selectReadingChapter(currentIdx);
        setBookTocActiveChapter(currentIdx, true);
    }
    
    function syncContinuousNavigation(index) {
        var total = Number(content.getAttribute('data-total-chapters'));
        function update(id, target) {
            var link = document.getElementById(id);
            if (!link) return;
            var available = target >= 0 && target < total;
            if (available) link.setAttribute('href', getChapterUrl(target));
            else link.removeAttribute('href');
            link.setAttribute('aria-disabled', available ? 'false' : 'true');
        }
        update('readerPreviousChapter', index - 1);
        update('mobilePrevChapter', index - 1);
        update('readerNextChapter', index + 1);
        update('mobileNextChapter', index + 1);
    }

    function getChapterUrl(idx) {
        return window.EpubBrowserURL.publicPath('/book/' + book_hash + '/chapter_' + idx + '.html');
    }
    
    function updateContinuousLoaders() {
        var bounds = content.getBoundingClientRect();
        var next = document.getElementById('scrollLoader');
        var previous = document.getElementById('scrollLoaderTop');
        if (next) next.hidden = bounds.bottom - next.offsetHeight > window.innerHeight + 1;
        if (previous) previous.hidden = bounds.top < -1;
    }

    function createContinuousLoader(id, message, retryLoad) {
        var loader = document.createElement('div');
        loader.className = 'continuous-scroll-loader';
        loader.id = id;
        loader.hidden = true;
        loader.innerHTML = '<span role="status"></span><button type="button" hidden></button>';
        var label = loader.querySelector('span');
        label.setAttribute('data-i18n', message);
        label.textContent = i18n.t(message);
        var retry = loader.querySelector('button');
        retry.setAttribute('data-i18n', 'annotations.retry');
        retry.textContent = i18n.t('annotations.retry');
        retry.onclick = function() {
            if (isLoadingChapter) return;
            loader.remove();
            retryLoad();
        };
        return loader;
    }

    function failContinuousLoad(loader) {
        isLoadingChapter = false;
        var label = loader.querySelector('span');
        label.setAttribute('data-i18n', 'reader.chapterLoadFailed');
        label.textContent = i18n.t('reader.chapterLoadFailed');
        loader.querySelector('button').hidden = false;
        updateContinuousLoaders();
    }

    function loadNextChapter() {
        var totalChapters = parseInt(content.getAttribute('data-total-chapters'), 10) || 999;

        // 找到最后已加载章节的下一章
        var maxLoaded = -1;
        for (var key in loadedChapters) {
            if (loadedChapters.hasOwnProperty(key)) {
                var k = parseInt(key, 10);
                if (k > maxLoaded) maxLoaded = k;
            }
        }
        var nextIdx = maxLoaded + 1;

        if (nextIdx >= totalChapters || loadedChapters[nextIdx]) return;
        if (isLoadingChapter || document.getElementById('scrollLoader')) return;

        isLoadingChapter = true;

        var loader = createContinuousLoader('scrollLoader', 'reader.loadingNextChapter', loadNextChapter);
        content.appendChild(loader);
        var revealTimer = setTimeout(function() {
            if (loader.isConnected) updateContinuousLoaders();
        }, 150);

        activeContinuousChapterRequest += 1;
        var requestId = activeContinuousChapterRequest;
        continuousChapterXhr = requestBookContent(getChapterUrl(nextIdx), function(html) {
            if (requestId !== activeContinuousChapterRequest) return;
            var tempDiv = document.createElement('div');
            tempDiv.innerHTML = html;
            var chapterContent = tempDiv.querySelector('#eb-content');
            if (!chapterContent || chapterContent.getAttribute('data-book-hash') !== cacheBook.id ||
                chapterContent.getAttribute('data-chapter-index') !== String(nextIdx)) return false;
            clearTimeout(revealTimer);
            continuousChapterXhr = null;
            loader.remove();
            // 提取章节标题
            var chapterTitle = chapterContent.getAttribute('data-chapter-title') || '';
            if (!chapterTitle) {
                var pageTitle = tempDiv.querySelector('title');
                if (pageTitle) {
                    chapterTitle = pageTitle.textContent.split(' - ')[0].trim();
                }
            }

            // 添加章节分隔符和可淘汰的章节容器
            var chapterSection = document.createElement('section');
            chapterSection.className = 'continuous-chapter';
            chapterSection.setAttribute('data-chapter-index', nextIdx);
            chapterSection.setAttribute('data-chapter-title', chapterTitle || '');

            // 追加章节内容
            var childNodes = chapterContent.childNodes;
            for (var i = 0; i < childNodes.length; i++) {
                chapterSection.appendChild(childNodes[i].cloneNode(true));
            }
            var viewportAnchor = EpubViewportAnchor.capture(content);
            content.appendChild(chapterSection);
            prepareChapterCodeBlocks(chapterSection);
            highlightCodeBlocks(chapterSection);
            dispatchChapterContentLifecycle('added', chapterSection);

            loadedChapters[nextIdx] = true;
            pruneContinuousWindow('next', nextIdx);
            EpubViewportAnchor.restoreAfterLayout(viewportAnchor);
            EpubViewportAnchor.restoreOnImageLoad(viewportAnchor, chapterSection);

            // 对新增内容重新绑定 Fancybox
            if (typeof Fancybox !== 'undefined') {
                if (typeof Fancybox !== 'undefined') Fancybox.bind('#eb-content img', {});
            }
            isLoadingChapter = false;
            refreshContinuousAnnotations();
            ensureContinuousScrollBuffer();
        }, function() {
            if (requestId !== activeContinuousChapterRequest) return;
            continuousChapterXhr = null;
            clearTimeout(revealTimer);
            failContinuousLoad(loader);
        });
    }

    function loadPrevChapter() {
        if (!loadPreviousOnScroll) return;
        // 找到最先已加载章节的前一章
        var minLoaded = Infinity;
        for (var key in loadedChapters) {
            if (loadedChapters.hasOwnProperty(key)) {
                var k = parseInt(key, 10);
                if (k < minLoaded) minLoaded = k;
            }
        }
        var prevIdx = minLoaded - 1;

        if (!isFinite(prevIdx) || prevIdx < 0 || loadedChapters[prevIdx]) return;
        if (isLoadingChapter || document.getElementById('scrollLoaderTop')) return;

        isLoadingChapter = true;

        var loader = createContinuousLoader('scrollLoaderTop', 'reader.loadingPreviousChapter', loadPrevChapter);
        content.insertBefore(loader, content.firstChild);
        var revealTimer = setTimeout(function() {
            if (loader.isConnected) updateContinuousLoaders();
        }, 150);

        activeContinuousChapterRequest += 1;
        var requestId = activeContinuousChapterRequest;
        continuousChapterXhr = requestBookContent(getChapterUrl(prevIdx), function(html) {
            if (requestId !== activeContinuousChapterRequest) return;
            var tempDiv = document.createElement('div');
            tempDiv.innerHTML = html;
            var chapterContent = tempDiv.querySelector('#eb-content');
            if (!chapterContent || chapterContent.getAttribute('data-book-hash') !== cacheBook.id ||
                chapterContent.getAttribute('data-chapter-index') !== String(prevIdx)) return false;
            clearTimeout(revealTimer);
            continuousChapterXhr = null;
            var viewportAnchor = EpubViewportAnchor.capture(content);
            loader.remove();
            var chapterTitle = chapterContent.getAttribute('data-chapter-title') || '';
            if (!chapterTitle) {
                var pageTitle = tempDiv.querySelector('title');
                if (pageTitle) {
                    chapterTitle = pageTitle.textContent.split(' - ')[0].trim();
                }
            }

            // 创建可淘汰的章节容器
            var chapterSection = document.createElement('section');
            chapterSection.className = 'continuous-chapter';
            chapterSection.setAttribute('data-chapter-index', prevIdx);
            chapterSection.setAttribute('data-chapter-title', chapterTitle || '');


            var childNodes = chapterContent.childNodes;
            for (var i = 0; i < childNodes.length; i++) {
                chapterSection.appendChild(childNodes[i].cloneNode(true));
            }

            // 插入到内容最前面
            if (content.firstChild) {
                content.insertBefore(chapterSection, content.firstChild);
            } else {
                content.appendChild(chapterSection);
            }
            prepareChapterCodeBlocks(chapterSection);
            highlightCodeBlocks(chapterSection);
            dispatchChapterContentLifecycle('added', chapterSection);

            loadedChapters[prevIdx] = true;
            pruneContinuousWindow('previous', prevIdx);
            if (typeof Fancybox !== 'undefined') {
                if (typeof Fancybox !== 'undefined') Fancybox.bind('#eb-content img', {});
            }
            EpubViewportAnchor.restoreAfterLayout(viewportAnchor);
            EpubViewportAnchor.restoreOnImageLoad(viewportAnchor, chapterSection);
            isLoadingChapter = false;
            refreshContinuousAnnotations();
        }, function() {
            if (requestId !== activeContinuousChapterRequest) return;
            continuousChapterXhr = null;
            clearTimeout(revealTimer);
            failContinuousLoad(loader);
        });
    }

    function saveContinuousScrollProgress() {
        // 保存全局阅读进度：基于已加载的所有章节计算当前阅读百分比
        var totalChapters = parseInt(content.getAttribute('data-total-chapters'), 10);
        if (!totalChapters) return;

        // The OPF spine index is encoded on each loaded chapter.  Never infer
        // it from separator position: continuous reading can prepend chapters
        // and prune the window, so separator order is not chapter_N order.
        updateContinuousReadingChapter();
        var currentVisibleChapter = visibleChapterIndex;
        if (isNaN(currentVisibleChapter)) {
            currentVisibleChapter = parseInt(chapter_index, 10);
        }
        
        var key = 'continuous_' + book_hash;
        localStorage.setItem(key, JSON.stringify({
            scrollY: window.scrollY,
            chapterIndex: currentVisibleChapter,
            timestamp: Date.now()
        }));
    }
    
    function loadContinuousScrollProgress() {
        var key = 'continuous_' + book_hash;
        var saved = localStorage.getItem(key);
        if (saved) {
            try {
                var data = JSON.parse(saved);
                if (data.scrollY > 0) {
                    setTimeout(function() {
                        window.scrollTo(0, data.scrollY);
                        var total = document.documentElement.scrollHeight - window.innerHeight;
                        var pct = Math.round((data.scrollY / total) * 100);
                        showNotification(i18n.t('reader.progressLoadedPercent', { percent: pct }), 'info');
                    }, 1000);
                }
            } catch(e) {}
        }
    }
    
    function escapeHtml(text) {
        var div = document.createElement('div');
        div.appendChild(document.createTextNode(text));
        return div.innerHTML;
    }
    
    // 绑定 continuous scroll toggle 开关
    var continuousScrollToggle = document.getElementById('continuousScrollToggle');
    var continuousScrollTip = document.getElementById('continuousScrollTip');
    var showReadingProgressBarToggle = document.getElementById('showReadingProgressBarToggle');
    var desktopChapterSidebarToggle = document.getElementById('desktopChapterSidebarToggle');
    var autoHideDesktopChapterSidebarToggle = document.getElementById('autoHideDesktopChapterSidebarToggle');
    var autoHideDesktopToolbarToggle = document.getElementById('autoHideDesktopToolbarToggle');
    var arrowKeyNavigationToggle = document.getElementById('arrowKeyNavigationToggle');
    var spaceKeyNavigationToggle = document.getElementById('spaceKeyNavigationToggle');
    var navigationBehaviorSettings = document.querySelector('.navigation-behavior-settings');

    function syncPaginationSettingsAvailability() {
        if (clickPageToggle) {
            clickPageToggle.disabled = !isPaginationMode;
            clickPageToggle.setAttribute('aria-disabled', clickPageToggle.disabled ? 'true' : 'false');
        }
        if (desktopChapterSidebarToggle) {
            desktopChapterSidebarToggle.disabled = isPaginationMode;
            desktopChapterSidebarToggle.setAttribute('aria-disabled', isPaginationMode ? 'true' : 'false');
        }
        if (autoHideDesktopChapterSidebarToggle) {
            autoHideDesktopChapterSidebarToggle.disabled = isPaginationMode || !showDesktopChapterSidebar;
            autoHideDesktopChapterSidebarToggle.setAttribute(
                'aria-disabled',
                autoHideDesktopChapterSidebarToggle.disabled ? 'true' : 'false'
            );
        }
        if (navigationBehaviorSettings) {
            navigationBehaviorSettings.disabled = isPaginationMode;
            navigationBehaviorSettings.setAttribute('aria-disabled', isPaginationMode ? 'true' : 'false');
        }
    }

    syncPaginationSettingsAvailability();
    if (arrowKeyNavigationToggle) {
        arrowKeyNavigationToggle.checked = arrowKeyNavigationEnabled;
        arrowKeyNavigationToggle.addEventListener('change', function() {
            arrowKeyNavigationEnabled = this.checked;
            setReadingPreference('arrowKeyNavigation', arrowKeyNavigationEnabled ? 'true' : 'false');
        });
    }
    if (spaceKeyNavigationToggle) {
        spaceKeyNavigationToggle.checked = spaceKeyNavigationEnabled;
        spaceKeyNavigationToggle.addEventListener('change', function() {
            spaceKeyNavigationEnabled = this.checked;
            setReadingPreference('spaceKeyNavigation', spaceKeyNavigationEnabled ? 'true' : 'false');
        });
    }
    var keepMobileToolbarVisibleToggle = document.getElementById('keepMobileToolbarVisibleToggle');
    if (keepMobileToolbarVisibleToggle) {
        keepMobileToolbarVisibleToggle.checked = keepMobileToolbarVisible;
        keepMobileToolbarVisibleToggle.addEventListener('change', function() {
            keepMobileToolbarVisible = this.checked;
            setReadingPreference('keepMobileToolbarVisible', keepMobileToolbarVisible ? 'true' : 'false');
            updateScrollToTopVisibility();
            mobileToolbarController.setAlwaysVisible(
                keepMobileToolbarVisible || isPaginationMode,
                window.pageYOffset || document.documentElement.scrollTop
            );
        });
    }
    if (showReadingProgressBarToggle) {
        showReadingProgressBarToggle.checked = showReadingProgressBar;
        showReadingProgressBarToggle.addEventListener('change', function() {
            showReadingProgressBar = this.checked;
            setReadingPreference('showReadingProgressBar', showReadingProgressBar ? 'true' : 'false');
            applyReadingProgressBarVisibility(showReadingProgressBar);
        });
    }
    if (desktopChapterSidebarToggle) {
        desktopChapterSidebarToggle.checked = showDesktopChapterSidebar;
        desktopChapterSidebarToggle.addEventListener('change', function() {
            showDesktopChapterSidebar = this.checked;
            setReadingPreference(
                'desktopChapterSidebar',
                showDesktopChapterSidebar ? 'true' : 'false'
            );
            applyDesktopChapterSidebar();
            syncPaginationSettingsAvailability();
            if (showDesktopChapterSidebar) setBookTocActiveChapter(visibleChapterIndex, true);
        });
    }
    if (autoHideDesktopChapterSidebarToggle) {
        autoHideDesktopChapterSidebarToggle.checked = autoHideDesktopChapterSidebar;
        autoHideDesktopChapterSidebarToggle.addEventListener('change', function() {
            autoHideDesktopChapterSidebar = this.checked;
            setReadingPreference(
                'autoHideDesktopChapterSidebar',
                autoHideDesktopChapterSidebar ? 'true' : 'false'
            );
            applyDesktopChapterSidebar();
        });
    }
    if (autoHideDesktopToolbarToggle) {
        autoHideDesktopToolbarToggle.checked = autoHideDesktopToolbar;
        autoHideDesktopToolbarToggle.addEventListener('change', function() {
            autoHideDesktopToolbar = this.checked;
            setReadingPreference(
                'autoHideDesktopToolbar',
                autoHideDesktopToolbar ? 'true' : 'false'
            );
            applyDesktopToolbarPreference();
        });
    }
    var continuousDirectionRow = document.getElementById('continuousScrollDirection');
    function syncContinuousDirection() {
        if (!continuousDirectionRow) return;
        continuousDirectionRow.hidden = !isContinuousScroll || isPaginationMode;
        var choices = continuousDirectionRow.querySelectorAll('input[type="radio"]');
        for (var i = 0; i < choices.length; i++) {
            choices[i].checked = choices[i].value === (loadPreviousOnScroll ? 'both' : 'down');
        }
    }
    if (continuousDirectionRow) {
        syncContinuousDirection();
        continuousDirectionRow.addEventListener('change', function(event) {
            if (event.target.name !== 'continuousScrollDirection') return;
            loadPreviousOnScroll = event.target.value !== 'down';
            localStorage.setItem('continuousScrollLoadPrevious', loadPreviousOnScroll ? 'true' : 'false');
            syncContinuousDirection();
        });
    }
    if (continuousScrollToggle) {
        // 翻页模式下禁用该开关
        if (isPaginationMode) {
            continuousScrollToggle.disabled = true;
            continuousScrollToggle.setAttribute('aria-disabled', 'true');
            continuousScrollToggle.checked = false;
            if (continuousScrollTip) {
                continuousScrollTip.setAttribute('data-tip', i18n.t('settings.continuousScrollUnavailable'));
            }
        } else {
            continuousScrollToggle.disabled = false;
            continuousScrollToggle.setAttribute('aria-disabled', 'false');
            continuousScrollToggle.checked = isContinuousScroll;
            if (continuousScrollTip) {
                continuousScrollTip.setAttribute('data-tip', i18n.t('settings.continuousScrollTip'));
            }
        }
        
        continuousScrollToggle.addEventListener('change', function() {
            // 翻页模式下不允许切换
            if (isPaginationMode) {
                this.checked = false;
                showNotification(i18n.t('reader.continuousScrollRequiresScrolling'), 'warning');
                return;
            }
            
            isContinuousScroll = this.checked;
            syncContinuousDirection();
            if (window.EpubReaderLayout) {
                syncChapterOutlineVisibility();
            }
            localStorage.setItem('continuousScroll', isContinuousScroll ? 'true' : 'false');
            if (!window.epubBrowserCache) window.epubBrowserCache = {};
            window.epubBrowserCache.continuousScroll = isContinuousScroll ? 'true' : 'false';
            
            if (isContinuousScroll) {
                showNotification(i18n.t('reader.continuousScrollEnabledReloading'), 'info');
            } else {
                showNotification(i18n.t('reader.continuousScrollDisabledReloading'), 'info');
            }
            // 重新加载以应用/取消连续滚动模式
            setTimeout(function() { location.reload(); }, 500);
        });
    }
    
    // 设置项的 hint tooltip（动态挂到 body，避免被 settings-content 的 overflow 裁剪）
    var settingsTips = document.querySelectorAll('[data-settings-tip]');
    var settingsTipTooltip = null;
    var settingsTipOwner = null;

    function hideSettingsTip(owner) {
        if (owner && owner !== settingsTipOwner) return;
        if (settingsTipTooltip) settingsTipTooltip.remove();
        settingsTipTooltip = null;
        settingsTipOwner = null;
    }

    function showSettingsTip(owner) {
        var tipText = owner.getAttribute('data-tip');
        if (!tipText) return;
        hideSettingsTip();

        settingsTipTooltip = document.createElement('div');
        settingsTipTooltip.className = 'settings-info-tooltip';
        settingsTipTooltip.setAttribute('role', 'tooltip');
        settingsTipTooltip.textContent = tipText;
        document.body.appendChild(settingsTipTooltip);
        settingsTipOwner = owner;

        var iconRect = owner.getBoundingClientRect();
        var tooltipRect = settingsTipTooltip.getBoundingClientRect();
        var tooltipCenter = iconRect.left + iconRect.width / 2;
        var viewportPadding = 20;
        var halfWidth = tooltipRect.width / 2;
        tooltipCenter = Math.max(viewportPadding + halfWidth, tooltipCenter);
        tooltipCenter = Math.min(window.innerWidth - viewportPadding - halfWidth, tooltipCenter);
        settingsTipTooltip.style.left = tooltipCenter + 'px';
        settingsTipTooltip.style.transform = 'translateX(-50%)';
        settingsTipTooltip.style.bottom = (window.innerHeight - iconRect.top + 8) + 'px';
    }

    settingsTips.forEach(function(settingsTip) {
        settingsTip.addEventListener('mouseenter', function() { showSettingsTip(settingsTip); });
        settingsTip.addEventListener('mouseleave', function() { hideSettingsTip(settingsTip); });
        settingsTip.addEventListener('focus', function() { showSettingsTip(settingsTip); });
        settingsTip.addEventListener('blur', function() { hideSettingsTip(settingsTip); });
        settingsTip.addEventListener('keydown', function(event) {
            if (event.key === 'Escape') {
                hideSettingsTip(settingsTip);
                settingsTip.blur();
            }
        });
    });

    scheduleNextChapterPrefetch();
    // Position bookmarks share the reader's layout and TOC lifecycle, but keep
    // their storage and semantics separate from automatic progress/annotations.
    window.EpubReaderBookmarkBridge = {
        reveal: function(target, rect, index, referenceY) {
            if (isPaginationMode && pageWidth) {
                var canvas = content.getBoundingClientRect();
                showPage(Math.floor((rect.left - canvas.left + content.scrollLeft) / pageWidth));
                // A zoomed PDF page can be taller than the pagination canvas.
                // Its original-page point still needs a vertical canvas offset.
                if (target.hasAttribute('data-pdf-page-number')) {
                    content.scrollTop += rect.top - referenceY;
                }
            } else {
                window.scrollBy(0, rect.top - referenceY);
            }
            visibleChapterIndex = index;
            selectReadingChapter(index);
            setBookTocActiveChapter(index, true);
            updateTocHighlight();
        }
    };

    window.dispatchEvent(new CustomEvent('epub-browser:bookmark-reader-ready'));

}

window.initScriptChapter = initScript;
