"use strict";
(() => {
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const fine = matchMedia("(pointer: fine)");
  const root = document.documentElement;
  const progress = document.querySelector(".mfr-progress");
  let lenis, observer, frame = 0;
  const sections = Array.from(document.querySelectorAll("#workflow .mfr-workflow,#doctor,#probe,#compare,#reports .mfr-evidence,#faq .mfr-faq"));
  const showProgress = () => {
    frame = 0;
    if (!progress) return;
    const total = root.scrollHeight - innerHeight;
    const ratio = total > 0 ? Math.max(0, Math.min(1, scrollY / total)) : 0;
    progress.style.transform = "scaleX(" + ratio + ")";
  };
  const onScroll = () => { if (!frame) frame = requestAnimationFrame(showProgress); };
  function setMotion() {
    lenis?.destroy();
    lenis = null;
    observer?.disconnect();
    root.classList.remove("mfr-motion-ready");
    if (motion.matches) return;
    if (fine.matches && typeof window.Lenis === "function") {
      lenis = new window.Lenis({autoRaf:true, smoothWheel:true, lerp:.108, wheelMultiplier:1, syncTouch:false, anchors:{offset:-84}, allowNestedScroll:true});
    }
    if ("IntersectionObserver" in window) {
      root.classList.add("mfr-motion-ready");
      observer = new IntersectionObserver((entries, obs) => {
        for (const entry of entries) if (entry.isIntersecting) {
          entry.target.classList.add("mfr-in");
          obs.unobserve(entry.target);
        }
      }, {threshold:.1});
      for (const item of sections) {
        item.setAttribute("data-reveal", "");
        if (!item.classList.contains("mfr-in")) observer.observe(item);
      }
    }
    showProgress();
  }
  addEventListener("scroll", onScroll, {passive:true});
  addEventListener("resize", onScroll, {passive:true});
  motion.addEventListener("change", setMotion);
  fine.addEventListener("change", setMotion);
  setMotion();
})();
