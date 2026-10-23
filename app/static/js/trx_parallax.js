/*
 * Animaciones del resumen de transacciones con GSAP + ScrollTrigger.
 * - [data-expand]: la ilustración se expande (clip-path) al entrar en pantalla.
 * - [data-expand-image]: la imagen interior se des-amplía mientras se expande.
 * - [data-depth]: capas SVG con parallax ligado al scroll (positivo = más rápido).
 * - [data-reveal]: textos que aparecen escalonados.
 * El contenido se inyecta dinámicamente, por eso se reinicia con cada carga.
 */
(function () {
    let contexto = null;

    const CLIP_FINAL = 'inset(0% 0% 0% 0% round 22px)';
    const CLIP_INICIAL = 'inset(8% 12% 8% 12% round 34px)';
    const RECORRIDO_PARALLAX = 70;

    function iniciarParallaxResumen() {
        if (contexto) {
            contexto.revert();
            contexto = null;
        }

        const raiz = document.getElementById('trx-summary');
        if (!raiz) return;
        if (!window.gsap || !window.ScrollTrigger) {
            raiz.classList.add('is-static');
            return;
        }

        gsap.registerPlugin(ScrollTrigger);
        const scroller = document.getElementById('main-content') || window;

        contexto = gsap.context(() => {
            const mm = gsap.matchMedia();

            mm.add('(prefers-reduced-motion: no-preference)', () => {
                raiz.querySelectorAll('[data-expand]').forEach(media => {
                    const imagen = media.querySelector('[data-expand-image]');
                    const textos = (media.closest('.trx-period, .trx-last, .trx-hero') || media)
                        .querySelectorAll('[data-reveal]');
                    const linea = media.querySelector('.trx-scene-line');

                    // Las tarjetas de la fila se expanden una tras otra.
                    const tarjeta = media.closest('.trx-periods > *');
                    const orden = tarjeta ? [...tarjeta.parentElement.children].indexOf(tarjeta) : 0;
                    const entrada = gsap.timeline({
                        scrollTrigger: { trigger: media, scroller, start: 'top 92%', once: true },
                        delay: orden * 0.12,
                    });

                    entrada.fromTo(media,
                        { clipPath: media.dataset.expandFrom || CLIP_INICIAL },
                        { clipPath: CLIP_FINAL, duration: 1.5, ease: 'expo.out' });

                    if (imagen) {
                        entrada.fromTo(imagen,
                            { scale: 1.28, transformOrigin: '50% 50%' },
                            { scale: 1, duration: 1.9, ease: 'expo.out' }, 0);
                    }

                    if (linea) {
                        const largo = linea.getTotalLength();
                        entrada.fromTo(linea,
                            { strokeDasharray: largo, strokeDashoffset: largo },
                            { strokeDashoffset: 0, duration: 1.6, ease: 'power2.inOut' }, 0.25);
                    }

                    if (textos.length) {
                        entrada.fromTo(textos,
                            { y: 26, autoAlpha: 0 },
                            { y: 0, autoAlpha: 1, duration: 0.9, ease: 'power3.out', stagger: 0.08 }, 0.2);
                    }

                    // Parallax: cada capa recorre una distancia proporcional a su profundidad.
                    media.querySelectorAll('[data-depth]').forEach(capa => {
                        const profundidad = parseFloat(capa.dataset.depth) || 0;
                        gsap.fromTo(capa,
                            { y: -RECORRIDO_PARALLAX * profundidad },
                            {
                                y: RECORRIDO_PARALLAX * profundidad,
                                ease: 'none',
                                scrollTrigger: {
                                    trigger: media,
                                    scroller,
                                    start: 'top bottom',
                                    end: 'bottom top',
                                    scrub: 0.8,
                                },
                            });
                    });
                });

                // Ligera elevación de las tarjetas a distinta velocidad.
                raiz.querySelectorAll('.trx-periods > *').forEach((tarjeta, indice) => {
                    gsap.fromTo(tarjeta,
                        { y: 18 + indice * 10 },
                        {
                            y: 0,
                            ease: 'none',
                            scrollTrigger: { trigger: tarjeta, scroller, start: 'top bottom', end: 'top 55%', scrub: 0.6 },
                        });
                });
            });
        }, raiz);

        ScrollTrigger.refresh();
    }

    window.iniciarParallaxResumen = iniciarParallaxResumen;
})();
