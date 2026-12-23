/* Subtle scroll-reveal and sticky navigation polish */
(function () {
  const nav = document.getElementById("landingNav");
  if (nav) {
    const syncNav = () => nav.classList.toggle("scrolled", window.scrollY > 12);
    window.addEventListener("scroll", syncNav, { passive: true });
    syncNav();
  }

  const targets = document.querySelectorAll("[data-reveal]");
  if (!targets.length) return;

  if (!("IntersectionObserver" in window)) {
    targets.forEach((el) => el.classList.add("in-view"));
    return;
  }

  const io = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          const delay = Number(entry.target.dataset.delay || 0);
          if (delay > 0) {
            setTimeout(() => entry.target.classList.add("in-view"), delay);
          } else {
            entry.target.classList.add("in-view");
          }
          io.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12, rootMargin: "0px 0px -36px 0px" }
  );

  targets.forEach((el) => io.observe(el));
})();
