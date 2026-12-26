const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

const video = document.querySelector(".reel video");
const play = document.querySelector(".reel .play");
if (video && play) {
  const sync = () => {
    play.classList.toggle("is-paused", video.paused);
    play.setAttribute("aria-label", video.paused ? play.dataset.play : play.dataset.pause);
  };
  video.addEventListener("play", sync);
  video.addEventListener("pause", sync);
  play.addEventListener("click", () => (video.paused ? video.play().catch(() => {}) : video.pause()));
  if (still) {
    video.removeAttribute("autoplay");
    video.pause();
  }
  sync();
}

const marquee = document.querySelector(".marquee");
const motion = document.querySelector(".motion");
if (marquee && motion) {
  motion.addEventListener("click", () => {
    const paused = marquee.classList.toggle("paused");
    motion.textContent = paused ? motion.dataset.play : motion.dataset.pause;
  });
}
