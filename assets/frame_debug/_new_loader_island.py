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
        is_uniform = False
        if n_frames > 1:
            unique_ws = {fd["w"] for fd in non_zero}
            unique_hs = {fd["h"] for fd in non_zero}
            is_uniform = (len(unique_ws) == 1 and len(unique_hs) == 1)
            nominal_fh = list(unique_hs)[0]

        
        islands = []
        if is_uniform:
            try:
                from PIL import Image as _PIL
                raw_str = pygame.image.tostring(sheet, "RGBA")
                pil_img = _PIL.frombytes("RGBA", sheet.get_size(), raw_str)
                alpha = pil_img.split()[3]
                
                col_sums = [0] * sw
                for x in range(sw):
                    for y in range(sh):
                        col_sums[x] += alpha.getpixel((x, y))
                        
                in_island = False
                start = 0
                for x in range(sw):
                    if col_sums[x] > 0 and not in_island:
                        in_island = True
                        start = x
                    elif col_sums[x] == 0 and in_island:
                        in_island = False
                        islands.append((start, x))
                if in_island:
                    islands.append((start, sw))
            except Exception as e:
                print("Island detection failed:", e)

        
        raw_cuts = []
        is_full = []
        use_islands = (len(islands) == n_frames)
        
        float_idx = 0
        for i, fd in enumerate(frame_data):
            sx, sy, fw, fh = fd["x"], fd["y"], fd["w"], fd["h"]
            if fw == 0 or fh == 0:
                scale  = target_h / max(sh, 1)
                draw_w = max(1, int(sw * scale))
                raw_cuts.append(pygame.transform.smoothscale(sheet, (draw_w, target_h)))
                is_full.append(True)
                continue
                
            if use_islands:
                
                ix0, ix1 = islands[float_idx]
                sx = ix0
                act_w = ix1 - ix0
                act_h = min(nominal_fh, sh - sy)
                float_idx += 1
            elif is_uniform:
                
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

       
        uy0 = uy1 = None
        try:
            from PIL import Image as _PIL
            for surf, full in zip(raw_cuts, is_full):
                if full:
                    continue
                raw_str = pygame.image.tostring(surf, "RGBA")
                pil_surf = _PIL.frombytes("RGBA", surf.get_size(), raw_str)
                bbox = pil_surf.getbbox()
                if not bbox:
                    continue
                _, by0, _, by1 = bbox
                uy0 = by0 if uy0 is None else min(uy0, by0)
                uy1 = by1 if uy1 is None else max(uy1, by1)
                
            if uy0 is not None:
                PAD = 6
                uy0 = max(0, uy0 - PAD)
                ref_surf = next((s for s, f in zip(raw_cuts, is_full) if not f), None)
                ref_h = ref_surf.get_height() if ref_surf else sh
                uy1 = min(ref_h, uy1 + PAD)
                use_norm = (uy1 > uy0)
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
                cw = surf.get_width()
                ch = min(uy1, surf.get_height()) - uy0
                if cw > 0 and ch > 0:
                    try:
                        surf = surf.subsurface(pygame.Rect(0, uy0, cw, ch)).copy()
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
