/* La posición x y los segundos son independientes. Cada banda cambia de
   amplitud y de fase durante el recorrido. Ninguna depende del volumen. */
function heightAt(x, seconds) {
    const t = seconds
    const a = 2 * Math.PI * (x - t / 8.5)
    const bend = 0.14 * Math.sin(1.8*a + 1.16*t) + 0.055 * Math.sin(4*a - 0.58*t)
    const u = a + bend
    const amplitude = 26 + 10*Math.sin(1.17*a + 2.35*t)
    const main = amplitude * Math.sin(3*u)
    const secondary = (11 + 5*Math.sin(1.66*t)) * Math.sin(2*u + 1.12*t + 0.7)
    const peaks = (7 + 4*Math.cos(2.03*t)) * Math.sin(5*u - 1.33*t - 1.3)
    const detail = 5*Math.sin(7*a + 2.83*t) + 3*Math.sin(9*a - 0.82*t)
    return 82 + main + secondary + peaks + detail + 6*Math.sin(1.49*t)
}
