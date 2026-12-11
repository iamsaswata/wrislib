---
title: Explorer
hide:
  - navigation
  - toc
  - footer
---

<style>
  html,
  body {
    height: 100%;
    overflow: hidden;
  }
  body {
    display: flex;
    flex-direction: column;
  }
  .md-container {
    flex: 1 1 auto;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .md-main {
    flex: 1 1 auto;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .md-main__inner {
    margin: 0 !important;
    padding: 0 !important;
    max-width: 100% !important;
    width: 100%;
    min-width: 0;
    box-sizing: border-box;
    flex: 1 1 auto;
    display: flex;
    min-height: 0;
    overflow: hidden;
  }
  .md-content {
    max-width: 100% !important;
    width: 100%;
    min-width: 0;
    box-sizing: border-box;
    flex: 1 1 auto;
    display: flex;
    min-height: 0;
    overflow: hidden;
  }
  .md-content__inner {
    margin: 0 !important;
    padding: 0 !important;
    max-width: 100% !important;
    width: 100%;
    min-width: 0;
    box-sizing: border-box;
    flex: 1 1 auto;
    display: flex;
    min-height: 0;
    overflow: hidden;
  }
  .md-content__inner::before {
    display: none;
  }
  .md-typeset {
    display: flex;
    flex-direction: column;
    width: 100%;
    flex: 1 1 auto;
    min-height: 0;
    margin: 0;
    padding: 0;
  }
  .md-typeset > h1 {
    display: none;
  }
  .md-top,
  .md-footer {
    display: none !important;
  }
  .explorer-shell {
    width: 100%;
    flex: 1 1 auto;
    min-height: 0;
    margin: 0;
    padding: 0;
    overflow: hidden;
    display: flex;
  }
  .explorer-frame {
    width: 100%;
    height: 100%;
    border: 0;
    display: block;
  }
</style>

<div class="explorer-shell">
  <iframe class="explorer-frame" src="explorer/app.html" title="wrislib Station Explorer" loading="eager"></iframe>
</div>
