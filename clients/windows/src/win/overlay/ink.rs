//! A stationary click-through layer alongside the moving companion. Redraw
//! only when the list changes or an annotation is fading.
use super::*;

#[derive(Default)]
pub(super) struct Layer {
    entries: Vec<(Ink, f64)>,
    window: Option<(HWND, Surface)>,
    dirty: bool,
}

impl Layer {
    pub fn active(&self) -> bool {
        !self.entries.is_empty()
    }

    pub fn clear(&mut self) {
        self.entries.clear();
        self.dirty = true;
    }

    pub fn add(&mut self, ink: Ink, now: f64) {
        if ink.shape != "erase"
            && self
            .entries
            .first()
            .is_some_and(|(i, _)| i.mapping.region != ink.mapping.region)
        {
            self.clear();
        }
        let a = &ink.args;
        self.dirty = true;
        if let Some(id) = a["id"].as_str() {
            self.entries.retain(|(i, _)| i.args["id"] != id);
        }
        if ink.shape == "erase" {
            if a["id"].as_str().is_some_and(|s| s.eq_ignore_ascii_case("all"))
                || (a["id"].is_null() && !a["x"].is_number())
            {
                self.entries.clear();
                return;
            }
            if a["x"].is_number() {
                let x = num(a, "x");
                let y = num(a, "y");
                self.entries.retain(|(i, _)| {
                    let b = &i.args;
                    let (u, v) = if b["x2"].is_number() {
                        (num(b, "x2"), num(b, "y2"))
                    } else {
                        (num(b, "x"), num(b, "y"))
                    };
                    u < x || v < y || u > x + num(a, "w") || v > y + num(a, "h")
                });
            }
            return;
        }
        if self.entries.len() >= 32 {
            self.entries.remove(0);
        }
        let end = if a["keep"] == true {
            f64::INFINITY
        } else {
            now + ink.ttl_ms as f64 / 1000.
        };
        self.entries.push((ink, end));
    }

    pub fn tick(&mut self, now: f64) {
        if !self.dirty && !self.entries.iter().any(|(_, end)| *end - now < 0.35) {
            return;
        }
        self.dirty = false;
        self.entries.retain(|(_, end)| *end > now);
        let Some((ink, _)) = self.entries.first() else {
            self.close();
            return;
        };
        let [left, top, w, h] = ink.mapping.region;
        let (w, h) = (w.round() as i32, h.round() as i32);
        if self.window.as_ref().is_some_and(|(_, s)| s.w != w || s.h != h) {
            self.close();
        }
        if self.window.is_none() {
            match canvas(w, h) {
                Ok(pair) => self.window = Some(pair),
                Err(e) => {
                    eprintln!("drawing: {e}");
                    self.clear();
                    return;
                }
            }
        }
        if let Some((hwnd, surface)) = &mut self.window {
            let result = surface
                .draw(|pen| {
                    for (i, end) in &self.entries {
                        render_ink(pen, i, ((*end - now) / 0.35).clamp(0., 1.) as f32)?;
                    }
                    Ok(())
                })
                .and_then(|_| surface.present(*hwnd, left.round() as i32, top.round() as i32, 1.));
            if result.is_ok() {
                // SAFETY: this window is owned by the overlay thread.
                unsafe {
                    let _ = ShowWindow(*hwnd, SW_SHOWNOACTIVATE);
                }
            } else {
                self.close();
            }
        }
    }

    fn close(&mut self) {
        if let Some((hwnd, _)) = self.window.take() {
            // SAFETY: created by this thread, removed exactly once.
            unsafe {
                let _ = DestroyWindow(hwnd);
            }
        }
    }
}

impl Drop for Layer {
    fn drop(&mut self) {
        self.close();
    }
}

fn canvas(w: i32, h: i32) -> Result<(HWND, Surface), String> {
    let surface = Surface::new(w, h)?;
    // SAFETY: same registered class, thread and styles as the companion.
    unsafe {
        let hwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            CLASS,
            w!("Echo ink"),
            WS_POPUP,
            0,
            0,
            w,
            h,
            None,
            None,
            Some(GetModuleHandleW(None).map_err(|e| e.to_string())?.into()),
            None,
        )
        .map_err(|e| e.to_string())?;
        // Demo recordings only (ECHO_SHOW_OVERLAY_IN_CAPTURE=1): drawings show in captures.
        if crate::win::overlay::show_overlay_in_capture() {
        } else if let Err(e) = SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE) {
            let _ = DestroyWindow(hwnd);
            return Err(e.to_string());
        }
        Ok((hwnd, surface))
    }
}

fn num(a: &serde_json::Value, k: &str) -> f32 {
    a[k].as_f64().unwrap_or_default() as f32
}

fn render_ink(p: &Pen, i: &Ink, alpha: f32) -> Result<(), String> {
    let a = &i.args;
    let [_, _, width, height] = i.mapping.region;
    let (w, h) = (width as f32, height as f32);
    let sx = w / i.mapping.frame[0] as f32;
    let sy = h / i.mapping.frame[1] as f32;
    let k = paint::scale();
    let mut x = (num(a, "x") + 0.5) * sx;
    let mut y = (num(a, "y") + 0.5) * sy;
    let color_name = a["color"].as_str().unwrap_or("").trim().to_ascii_lowercase();
    let color = match color_name.as_str() {
        "red" => 0xe5484d,
        "green" => 0x20cf81,
        "orange" | "peach" => 0xff9b71,
        "yellow" | "amber" => 0xffd132,
        "cyan" | "teal" => 0x38bdf8,
        "blue" => 0x408aff,
        "purple" | "violet" => 0x9d6be0,
        "pink" => 0xeb6ea3,
        "white" => 0xffffff,
        "black" => 0x000000,
        hex => hex
            .strip_prefix('#')
            .and_then(|s| s.get(..6))
            .and_then(|s| u32::from_str_radix(s, 16).ok())
            .unwrap_or(0xeb6ea3),
    };
    let ink = Rgba::hex(color, alpha);
    let dark = Rgba::hex(0x14151c, 0.93 * alpha);
    let white = Rgba::hex(0xffffff, alpha);
    let weight = if a["width"].is_number() { num(a, "width") } else { 3. } * k;
    let label = a["label"].as_str().or(a["text"].as_str()).unwrap_or("").to_string();
    match i.shape.as_str() {
        "circle" => {
            let r = num(a, "r") * sx;
            p.ring(x, y, r, white, weight + 3.);
            p.ring(x, y, r, ink, weight);
            x += r;
        }
        "box" | "highlight" | "ellipse" => {
            let (bw, bh) = (num(a, "w") * sx, num(a, "h") * sy);
            for (color, stroke) in [(white, weight + 3.), (ink, weight)] {
                p.round_rect_line(
                    x,
                    y,
                    bw,
                    bh,
                    if i.shape == "ellipse" { bw.max(bh) } else { 6. * k },
                    color,
                    stroke,
                );
            }
            x += bw;
        }
        "arrow" | "line" => {
            let (u, v0) = ((num(a, "x1") + 0.5) * sx, (num(a, "y1") + 0.5) * sy);
            x = (num(a, "x2") + 0.5) * sx;
            y = (num(a, "y2") + 0.5) * sy;
            let angle = (y - v0).atan2(x - u);
            for (color, stroke) in [(white, weight + 3.), (ink, weight)] {
                p.line(v(u, v0), v(x, y), color, stroke);
                if i.shape == "arrow" {
                    for d in [-0.5, 0.5] {
                        p.line(
                            v(x, y),
                            v(x - 17. * k * (angle + d).cos(), y - 17. * k * (angle + d).sin()),
                            color,
                            stroke,
                        );
                    }
                }
            }
        }
        "step" => {
            let n = paint::text(&a["n"].to_string(), 15. * k, 700, 40. * k, false)?;
            p.circle(x, y, 16. * k, p.solid(dark));
            p.ring(x, y, 16. * k, ink, 3. * k);
            p.text(&n, x - n.width / 2., y - n.height / 2., p.solid(white));
            x += 16. * k;
        }
        "stroke" | "marker" | "pen" => {
            let relative = i.shape != "stroke";
            let pts = &a[if relative { "moves" } else { "pts" }];
            let mut last = relative.then(|| v(x, y));
            for pt in pts.as_array().into_iter().flatten() {
                let u = pt[0].as_f64().unwrap_or_default() as f32 * sx;
                let b = pt[1].as_f64().unwrap_or_default() as f32 * sy;
                let next = if relative { v(x + u, y + b) } else { v(u, b) };
                if let Some(prev) = last {
                    if i.shape == "marker" {
                        p.line(prev, next, ink.alpha(0.45 * alpha), weight * 4.);
                    } else {
                        p.line(prev, next, ink, weight);
                    }
                }
                (x, y) = (next.X, next.Y);
                last = Some(next);
            }
        }
        "answer" if a["x"].is_null() => {
            x = 20. * k;
            y = 50. * k;
        }
        _ => {}
    }
    if !label.is_empty() {
        let pad = 10. * k;
        let text = paint::text(&label, 16. * k, 600, (440. * k).min(w * 0.8), true)?;
        let (tw, th) = (text.width + 2. * pad, text.height + 1.5 * pad);
        let left = (x + pad).clamp(0., (w - tw).max(0.));
        let top = (y - th / 2.).clamp(0., (h - th).max(0.));
        p.round_rect(left, top, tw, th, pad, p.solid(dark));
        p.round_rect_line(left, top, tw, th, pad, ink, 2. * k);
        p.text(&text, left + pad, top + 0.75 * pad, p.solid(white));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn render_annotations_offscreen() {
        let _ = super::super::super::init();
        let mut s = Surface::new_software(320, 200).unwrap();
        for shape in ["circle", "arrow", "label", "box", "answer", "step"] {
            let ink = Ink {
                shape: shape.into(),
                args: serde_json::json!({"x":50,"y":50,"r":10,"x1":10,"y1":20,"x2":50,"y2":60,"w":40,"h":20,"n":1}),
                mapping: freefall_client_core::plan::Mapping {
                    frame: [160, 100],
                    region: [0., 0., 320., 200.],
                },
                ttl_ms: 1000,
            };
            let mut ink = ink;
            if matches!(shape, "label" | "answer") {
                ink.args["text"] = serde_json::json!("Here");
            }
            s.draw(|pen| render_ink(pen, &ink, 1.)).unwrap();
            assert!(s.pixels().iter().any(|b| *b != 0), "{shape}");
        }
    }

    #[test]
    fn replacement_expiry_and_clear() {
        let mut layer = Layer::default();
        let ink = Ink {
            shape: "circle".into(),
            args: serde_json::json!({"id":"here","x":10,"y":20,"r":8}),
            mapping: freefall_client_core::plan::Mapping {
                frame: [100, 100],
                region: [0., 0., 200., 200.],
            },
            ttl_ms: 1000,
        };
        layer.add(ink.clone(), 0.);
        layer.add(ink.clone(), 0.1);
        assert_eq!(layer.entries.len(), 1);
        layer.tick(1.2);
        assert!(!layer.active());
        layer.add(ink, 2.);
        layer.clear();
        assert!(!layer.active());
    }
}
