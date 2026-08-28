def _load_frames_from_data(path: str, frame_data: list,
                            target_h: int) -> list[pygame.Surface]:
    if not path:
        return []
    if not os.path.isabs(path):
        resolved = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
        if os.path.isfile(resolved):
            path = resolved
    if not os.path.isfile(path):
        return []
    cache_key = f"fdata:{path}:{target_h}:{len(frame_data)}"
    if cache_key in _frame_cache:
        return _frame_cache[cache_key]
    try:
        sheet  = pygame.image.load(path).convert_alpha()
        sw, sh = sheet.get_size()

        
        non_zero = [fd for fd in frame_data if fd.get("w", 0) > 0 and fd.get("h", 0) > 0]
        n_frames  = len(non_zero)
        if n_frames > 1:
            unique_ws = {fd["w"] for fd in non_zero}
            unique_hs = {fd["h"] for fd in non_zero}
            use_float_bounds = (len(unique_ws) == 1 and len(unique_hs) == 1)
            nominal_fh = list(unique_hs)[0]
        else:
            use_float_bounds = False

        
        raw_cuts  = []
        is_full   = []
        float_idx = 0
        for fd in frame_data:
            sx, sy, fw, fh = fd["x"], fd["y"], fd["w"], fd["h"]
            if fw == 0 or fh == 0:
                scale  = target_h / max(sh, 1)
                draw_w = max(1, int(sw * scale))
                raw_cuts.append(pygame.transform.smoothscale(sheet, (draw_w, target_h)))
                is_full.append(True)
                continue
            if use_float_bounds:
                x0    = round(float_idx * sw / n_frames)
                x1    = round((float_idx + 1) * sw / n_frames)
                sx    = x0
                act_w = x1 - x0
                act_h = min(nominal_fh, sh - sy)
                float_idx += 1
            else:
                act_w = min(fw, sw - sx)
                act_h = min(fh, sh - sy)
            if act_w <= 0 or act_h <= 0:
                continue
            raw_cuts.append(sheet.subsurface(pygame.Rect(sx, sy, act_w, act_h)).copy())
            is_full.append(False)

        if not raw_cuts:
            _frame_cache[cache_key] = []
            return []

        
        ux0 = uy0 = ux1 = uy1 = None
        try:
            from PIL import Image as _PIL
            for surf, full in zip(raw_cuts, is_full):
                if full:
                    continue
                raw_str = pygame.image.tostring(surf, "RGBA")
                pil     = _PIL.frombytes("RGBA", surf.get_size(), raw_str)
                bbox    = pil.getbbox()
                if not bbox:
                    continue
                bx0, by0, bx1, by1 = bbox
                ux0 = bx0 if ux0 is None else min(ux0, bx0)
                uy0 = by0 if uy0 is None else min(uy0, by0)
                ux1 = bx1 if ux1 is None else max(ux1, bx1)
                uy1 = by1 if uy1 is None else max(uy1, by1)
            if ux0 is not None:
                PAD = 6
                ux0 = max(0, ux0 - PAD)
                uy0 = max(0, uy0 - PAD)
                ref_surf = next((s for s, f in zip(raw_cuts, is_full) if not f), None)
                ref_w = ref_surf.get_width()  if ref_surf else sw
                ref_h = ref_surf.get_height() if ref_surf else sh
                ux1 = min(ref_w, ux1 + PAD)
                uy1 = min(ref_h, uy1 + PAD)
                use_norm = (ux1 > ux0) and (uy1 > uy0)
            else:
                use_norm = False
        except ImportError:
            use_norm = False

        
        frames = []
        for surf, full in zip(raw_cuts, is_full):
            if full:
                frames.append(surf)
                continue
            if use_norm:
                cw = min(ux1, surf.get_width())  - ux0
                ch = min(uy1, surf.get_height()) - uy0
                if cw > 0 and ch > 0:
                    try:
                        surf = surf.subsurface(pygame.Rect(ux0, uy0, cw, ch)).copy()
                    except Exception:
                        pass
            scale  = target_h / max(surf.get_height(), 1)
            draw_w = max(1, int(surf.get_width() * scale))
            frames.append(pygame.transform.smoothscale(surf, (draw_w, target_h)))

        _frame_cache[cache_key] = frames
        return frames
    except Exception as e:
        print(f"[_load_frames_from_data] {path}: {e}")
        _frame_cache[cache_key] = []
        return []
