(() => {
    "use strict";

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const finePointer = window.matchMedia(
        "(hover: hover) and (pointer: fine)"
    );

    function splitMastheadTitle(title) {
        if (title.querySelector(".title-char")) {
            return Array.from(title.querySelectorAll(".title-char"));
        }

        const text = title.textContent.trim();
        if (!text) {
            return [];
        }

        title.setAttribute("aria-label", text);
        title.textContent = "";

        const glyphs = [];
        Array.from(text).forEach((glyph) => {
            if (/\s/.test(glyph)) {
                title.appendChild(document.createTextNode(glyph));
                return;
            }

            const span = document.createElement("span");
            span.className = "title-char";
            span.setAttribute("aria-hidden", "true");
            span.textContent = glyph;
            title.appendChild(span);
            glyphs.push(span);
        });

        return glyphs;
    }

    function animateEntrance() {
        if (reduceMotion.matches) {
            return;
        }

        const title = document.querySelector(".masthead-title");
        if (title && typeof title.animate === "function") {
            splitMastheadTitle(title).forEach((glyph, index) => {
                glyph.animate(
                    [
                        {
                            opacity: 0,
                            transform:
                                "translate3d(0, 0.62em, 0) rotate(2deg)",
                        },
                        {
                            opacity: 1,
                            transform: "translate3d(0, 0, 0) rotate(0deg)",
                        },
                    ],
                    {
                        duration: 720,
                        delay: index * 58,
                        easing: "cubic-bezier(0.16, 1, 0.3, 1)",
                        fill: "backwards",
                    }
                );
            });
        }

        const rule = document.querySelector(".intro-rule > span");
        if (rule && typeof rule.animate === "function") {
            rule.animate(
                [
                    { opacity: 0.35, transform: "scaleX(0)" },
                    { opacity: 1, transform: "scaleX(1)" },
                ],
                {
                    duration: 920,
                    easing: "cubic-bezier(0.16, 1, 0.3, 1)",
                    fill: "backwards",
                }
            );
        }
    }

    function readColor(token) {
        const value = getComputedStyle(document.documentElement)
            .getPropertyValue(token)
            .trim();
        const match = /^#([0-9a-f]{6})$/i.exec(value);
        if (!match) {
            return null;
        }

        const number = Number.parseInt(match[1], 16);
        return [(number >> 16) & 255, (number >> 8) & 255, number & 255];
    }

    function rgba(color, alpha) {
        if (!color) {
            return "rgba(0, 0, 0, 0)";
        }
        return `rgba(${color[0]}, ${color[1]}, ${color[2]}, ${alpha})`;
    }

    function initLineField() {
        const canvas = document.querySelector("[data-line-field]");
        if (!canvas || typeof canvas.getContext !== "function") {
            return;
        }

        const context = canvas.getContext("2d");
        if (!context) {
            return;
        }

        const colors = {
            signal: readColor("--signal"),
            blue: readColor("--signal-blue"),
            ember: readColor("--ember"),
            gold: readColor("--ember-soft"),
            ink: readColor("--ink"),
        };

        const reduced = reduceMotion.matches;
        const animateField =
            !reduced &&
            !document.body.matches(
                ".page-editor, .page-account, .page-auth, .page-status"
            );
        const ambientArt = document.querySelector(".ambient-art");
        const intro = document.querySelector(".intro");
        const pointer = { x: 0, y: 0, targetX: 0, targetY: 0 };
        let width = 0;
        let height = 0;
        let pixelRatio = 1;
        let lines = [];
        let frameId = 0;
        let resizeFrame = 0;
        let lastDraw = 0;
        let currentTime = 2.6;

        function lineSpec(index, count) {
            const ratio = (index + 0.5) / count;
            const warm = index % 5 === 1;
            const blue = index % 7 === 3;
            return {
                baseline: 0.10 + ratio * 0.78,
                amplitude:
                    (0.016 + (index % 4) * 0.006) *
                    Math.min(height, width * 0.72),
                frequency: 0.0021 + (index % 5) * 0.00055,
                speed: 0.18 + (index % 6) * 0.035,
                phase: index * 0.83,
                depth: 0.45 + (index % 4) * 0.2,
                color: warm
                    ? colors.ember
                    : blue
                      ? colors.blue
                      : colors.signal,
                alpha: warm ? 0.23 : blue ? 0.24 : 0.27,
                pulse: index % 4 === 1 || index % 7 === 3,
            };
        }

        function rebuildLines() {
            const count = width < 680 ? 13 : 19;
            lines = Array.from({ length: count }, (_, index) =>
                lineSpec(index, count)
            );
        }

        function yAt(line, x, time) {
            const nx = width > 0 ? x / width : 0.5;
            const centered = (nx - 0.5) * 2;
            const envelope = Math.exp(-centered * centered * 1.65);
            const edge =
                Math.sin(Math.min(Math.max(nx, 0), 1) * Math.PI) || 0;
            const baseline =
                line.baseline * height + pointer.y * 13 * line.depth;
            const drift =
                pointer.x * 18 * line.depth * Math.sin(nx * Math.PI);
            const wave =
                Math.sin(
                    x * line.frequency +
                        time * line.speed +
                        line.phase
                ) *
                line.amplitude *
                edge;
            const harmonic =
                Math.sin(
                    x * line.frequency * 2.35 -
                        time * line.speed * 1.45 +
                        line.phase * 1.6
                ) *
                line.amplitude *
                0.34 *
                envelope;
            return baseline + (wave + harmonic) * envelope + drift;
        }

        function draw(time) {
            context.clearRect(0, 0, width, height);
            context.save();
            context.lineCap = "round";
            context.lineJoin = "round";

            const step = Math.max(28, width / 42);
            lines.forEach((line) => {
                context.beginPath();
                for (let x = -step; x <= width + step; x += step) {
                    const y = yAt(line, x, time);
                    if (x === -step) {
                        context.moveTo(x, y);
                    } else {
                        context.lineTo(x, y);
                    }
                }
                context.strokeStyle = rgba(line.color, line.alpha);
                context.lineWidth = 1;
                context.stroke();

                if (!line.pulse) {
                    return;
                }

                const travel =
                    ((time * line.speed * 62 + line.phase * 173) %
                        (width + 220)) -
                    110;
                const tail = travel - 150;
                const pulseStep = Math.max(7, step * 0.32);
                context.beginPath();
                let started = false;
                for (let x = tail; x <= travel; x += pulseStep) {
                    const y = yAt(line, x, time);
                    if (!started) {
                        context.moveTo(x, y);
                        started = true;
                    } else {
                        context.lineTo(x, y);
                    }
                }
                context.strokeStyle = rgba(line.color, 0.74);
                context.lineWidth = 1.6;
                context.stroke();

                const headY = yAt(line, travel, time);
                context.fillStyle = rgba(line.color, 0.98);
                context.beginPath();
                context.arc(travel, headY, 2, 0, Math.PI * 2);
                context.fill();
            });

            const scanY = ((time * 0.018) % 1) * height;
            const scanGradient = context.createLinearGradient(
                0,
                scanY,
                width,
                scanY
            );
            scanGradient.addColorStop(0, rgba(colors.blue, 0));
            scanGradient.addColorStop(0.35, rgba(colors.signal, 0.14));
            scanGradient.addColorStop(0.68, rgba(colors.ember, 0.10));
            scanGradient.addColorStop(1, rgba(colors.ink, 0));
            context.strokeStyle = scanGradient;
            context.lineWidth = 1;
            context.beginPath();
            context.moveTo(0, scanY);
            context.lineTo(width, scanY);
            context.stroke();
            context.restore();
        }

        function resizeCanvas() {
            pixelRatio = Math.min(2, window.devicePixelRatio || 1);
            width = window.innerWidth;
            height = window.innerHeight;
            canvas.width = Math.round(width * pixelRatio);
            canvas.height = Math.round(height * pixelRatio);
            canvas.style.width = `${width}px`;
            canvas.style.height = `${height}px`;
            context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
            rebuildLines();
            draw(currentTime);
        }

        function frame(timestamp) {
            if (!document.hidden && timestamp - lastDraw >= 16) {
                currentTime = timestamp / 1000;
                pointer.x += (pointer.targetX - pointer.x) * 0.055;
                pointer.y += (pointer.targetY - pointer.y) * 0.055;
                if (ambientArt) {
                    ambientArt.style.transform =
                        `translate3d(${(-pointer.x * 9).toFixed(2)}px, ` +
                        `${(-pointer.y * 7).toFixed(2)}px, 0) scale(1.04)`;
                }
                if (intro) {
                    intro.style.setProperty(
                        "--hero-shift-x",
                        `${(-pointer.x * 10).toFixed(2)}px`
                    );
                    intro.style.setProperty(
                        "--hero-shift-y",
                        `${(-pointer.y * 7).toFixed(2)}px`
                    );
                    intro.style.setProperty(
                        "--spot-x",
                        `${(62 + pointer.x * 24).toFixed(1)}%`
                    );
                    intro.style.setProperty(
                        "--spot-y",
                        `${(38 + pointer.y * 18).toFixed(1)}%`
                    );
                }
                draw(currentTime);
                lastDraw = timestamp;
            }
            frameId = window.requestAnimationFrame(frame);
        }

        resizeCanvas();

        window.addEventListener(
            "resize",
            () => {
                if (resizeFrame) {
                    return;
                }
                resizeFrame = window.requestAnimationFrame(() => {
                    resizeFrame = 0;
                    resizeCanvas();
                });
            },
            { passive: true }
        );

        if (!animateField) {
            return;
        }

        document.addEventListener("visibilitychange", () => {
            if (document.hidden) {
                window.cancelAnimationFrame(frameId);
                frameId = 0;
            } else if (!frameId) {
                lastDraw = 0;
                frameId = window.requestAnimationFrame(frame);
            }
        });

        if (finePointer.matches) {
            window.addEventListener(
                "pointermove",
                (event) => {
                    pointer.targetX =
                        (event.clientX / Math.max(width, 1) - 0.5) * 2;
                    pointer.targetY =
                        (event.clientY / Math.max(height, 1) - 0.5) * 2;

                    if (event.target instanceof Element) {
                        const row = event.target.closest(".post-row");
                        if (row) {
                            const rect = row.getBoundingClientRect();
                            row.style.setProperty(
                                "--row-x",
                                `${(event.clientX - rect.left).toFixed(1)}px`
                            );
                            row.style.setProperty(
                                "--row-y",
                                `${(event.clientY - rect.top).toFixed(1)}px`
                            );
                        }
                    }
                },
                { passive: true }
            );
            document.documentElement.addEventListener(
                "pointerleave",
                () => {
                    pointer.targetX = 0;
                    pointer.targetY = 0;
                },
                { passive: true }
            );
        }

        frameId = window.requestAnimationFrame(frame);
    }

    function updateReadingProgress() {
        const progressBar = document.querySelector("[data-reading-progress]");
        if (!progressBar || !document.body.classList.contains("page-post")) {
            return;
        }

        const scrollableHeight =
            document.documentElement.scrollHeight - window.innerHeight;
        const progress =
            scrollableHeight > 0
                ? Math.min(Math.max(window.scrollY / scrollableHeight, 0), 1)
                : 0;

        progressBar.style.transform = `scaleX(${progress})`;
    }

    function initReadingProgress() {
        if (!document.querySelector("[data-reading-progress]")) {
            return;
        }

        let frameRequested = false;
        const requestUpdate = () => {
            if (frameRequested) {
                return;
            }
            frameRequested = true;
            window.requestAnimationFrame(() => {
                updateReadingProgress();
                frameRequested = false;
            });
        };

        updateReadingProgress();
        window.addEventListener("scroll", requestUpdate, { passive: true });
        window.addEventListener("resize", requestUpdate, { passive: true });
    }

    function initFieldCounters() {
        document.querySelectorAll("[data-counter-for]").forEach((counter) => {
            const field = document.getElementById(counter.dataset.counterFor);
            if (!field) {
                return;
            }

            const maxLength = field.getAttribute("maxlength");
            const unit = counter.dataset.countUnit || "";
            const render = () => {
                const length = field.value.length;
                counter.textContent = maxLength
                    ? `${length} / ${maxLength}`
                    : `${length}${unit ? ` ${unit}` : ""}`;
            };

            render();
            field.addEventListener("input", render);
        });
    }

    function initRouteTransitions() {
        const supportsViewTransitions = "startViewTransition" in document;
        let leaving = false;
        document.addEventListener("click", (event) => {
            if (
                event.defaultPrevented ||
                event.button !== 0 ||
                event.metaKey ||
                event.ctrlKey ||
                event.shiftKey ||
                event.altKey
            ) {
                return;
            }

            const link =
                event.target instanceof Element
                    ? event.target.closest("a[data-post-link]")
                    : null;
            if (
                !link ||
                link.target === "_blank" ||
                link.origin !== window.location.origin
            ) {
                return;
            }

            const clickedRow = link.closest(".post-row");
            if (clickedRow) {
                document.querySelectorAll(".post-row").forEach((row) => {
                    if (row !== clickedRow) {
                        row.style.viewTransitionName = "none";
                    }
                });
            }

            if (supportsViewTransitions || reduceMotion.matches) {
                return;
            }

            event.preventDefault();
            if (leaving) {
                return;
            }

            leaving = true;
            document.body.classList.add("is-route-leaving");
            window.setTimeout(() => {
                window.location.href = link.href;
            }, 190);
        });
    }

    animateEntrance();
    initLineField();
    initReadingProgress();
    initFieldCounters();
    initRouteTransitions();
})();
