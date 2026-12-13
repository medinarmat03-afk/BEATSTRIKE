import os
import random
import time

if os.environ.get("DISPLAY") is None:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
else:
    os.environ.setdefault("SDL_VIDEODRIVER", "x11")

import pygame

GAME_TITLE = "BEATSTRIKE"
LANE_KEYS = {pygame.K_a: 0, pygame.K_s: 1, pygame.K_d: 2, pygame.K_f: 3}
LANE_COLORS = [(255, 90, 90), (90, 180, 255), (120, 255, 120), (255, 200, 90)]
CHARACTER_OPTIONS = [
    {"name": "Gojo", "image": "Gojo.png"},
    {"name": "Itadori", "image": "Itadori idle.png"},
    {"name": "Mat", "image": "Mat idle.png"},
    {"name": "Vox", "image": "Vox idle.png"},
]


class BeatStrikeGame:
    def __init__(self, width=960, height=540):
        pygame.init()
        self.audio_available = False
        try:
            pygame.mixer.init()
            self.audio_available = True
        except pygame.error:
            self.audio_available = False

        self.width = width
        self.height = height
        self.screen = pygame.display.set_mode((self.width, self.height))
        pygame.display.set_caption(GAME_TITLE)
        self.clock = pygame.time.Clock()

        self.asset_dir = os.path.join(os.path.dirname(__file__), "assets")
        self.background = self.load_image("menu_bg.png")
        self.logo = self.load_image("pup_logo.png", (230, 230))
        self.character_index = 0
        self.character_options = CHARACTER_OPTIONS
        self.character_portrait = self.load_character(self.character_options[self.character_index]["image"])

        self.state = "menu"
        self.running = True
        self.score = 0
        self.combo = 0
        self.max_combo = 0
        self.notes = []
        self.spawn_timer = 0.0
        self.hit_line_y = self.height - 70
        self.hit_feedback = 0.0
        self.misses = 0
        self.lane_width = self.width // 4
        self.font = pygame.font.SysFont(None, 36)
        self.title_font = pygame.font.SysFont(None, 72)
        self.small_font = pygame.font.SysFont(None, 24)
        self.auto_quit_after = float(os.environ.get("BEATSTRIKE_AUTOQUIT_SECONDS", "0") or 0)
        self.started_at = time.monotonic()

    def load_image(self, filename, size=None):
        path = os.path.join(self.asset_dir, filename)
        if not os.path.exists(path):
            return None
        image = pygame.image.load(path).convert_alpha()
        if size is not None:
            image = pygame.transform.smoothscale(image, size)
        return image

    def load_character(self, filename):
        image = self.load_image(filename, (200, 200))
        if image is None:
            return None
        return image

    def reset_game(self):
        self.score = 0
        self.combo = 0
        self.max_combo = 0
        self.misses = 0
        self.notes = []
        self.spawn_timer = 0.8
        self.hit_feedback = 0.0
        self.state = "playing"

    def next_character(self, direction):
        self.character_index = (self.character_index + direction) % len(self.character_options)
        selected = self.character_options[self.character_index]
        self.character_portrait = self.load_character(selected["image"])

    def spawn_note(self):
        lane = random.randrange(4)
        radius = 18
        x = self.lane_width * lane + self.lane_width // 2
        y = -radius
        speed = random.randint(260, 420)
        color = LANE_COLORS[lane]
        self.notes.append({
            "lane": lane,
            "x": x,
            "y": y,
            "radius": radius,
            "speed": speed,
            "color": color,
        })

    def hit_note(self, lane):
        best_hit = None
        for note in self.notes:
            if note["lane"] == lane:
                distance = abs(note["y"] - self.hit_line_y)
                if distance <= 40:
                    if best_hit is None or distance < best_hit[0]:
                        best_hit = (distance, note)

        if best_hit is not None:
            _, note = best_hit
            self.notes.remove(note)
            self.combo += 1
            self.max_combo = max(self.max_combo, self.combo)
            self.hit_feedback = 0.35
            if note["y"] < self.hit_line_y:
                self.score += 210
            else:
                self.score += 160
            return True

        self.combo = 0
        self.hit_feedback = 0.15
        return False

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return

            if event.type == pygame.KEYDOWN:
                if self.state == "menu":
                    if event.key == pygame.K_LEFT:
                        self.next_character(-1)
                    elif event.key == pygame.K_RIGHT:
                        self.next_character(1)
                    elif event.key in (pygame.K_SPACE, pygame.K_RETURN):
                        self.reset_game()
                    elif event.key == pygame.K_q:
                        self.running = False
                elif self.state == "playing":
                    if event.key in LANE_KEYS:
                        lane = LANE_KEYS[event.key]
                        self.hit_note(lane)
                    elif event.key == pygame.K_ESCAPE:
                        self.state = "menu"
                elif self.state == "game_over":
                    if event.key in (pygame.K_SPACE, pygame.K_RETURN):
                        self.reset_game()
                    elif event.key == pygame.K_q:
                        self.running = False

            elif event.type == pygame.MOUSEBUTTONDOWN:
                if self.state == "menu":
                    self.reset_game()

    def update(self, dt):
        if self.auto_quit_after and (time.monotonic() - self.started_at) >= self.auto_quit_after:
            self.running = False
            return

        if self.hit_feedback > 0:
            self.hit_feedback = max(0.0, self.hit_feedback - dt)

        if self.state != "playing":
            return

        self.spawn_timer -= dt
        if self.spawn_timer <= 0:
            self.spawn_note()
            self.spawn_timer = max(0.35, 1.1 - min(self.score / 1500.0, 0.5))

        for note in list(self.notes):
            note["y"] += note["speed"] * dt
            if note["y"] >= self.hit_line_y + 35:
                self.notes.remove(note)
                self.combo = 0
                self.misses += 1
                if self.misses >= 5:
                    self.state = "game_over"

    def draw_menu(self):
        if self.background is not None:
            self.screen.blit(self.background, (0, 0))
        else:
            self.screen.fill((12, 17, 27))

        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((10, 12, 20, 180))
        self.screen.blit(overlay, (0, 0))

        title = self.title_font.render(GAME_TITLE, True, (255, 255, 255))
        subtitle = self.font.render("Press SPACE or click to start", True, (170, 180, 215))
        controls = self.small_font.render("A / S / D / F to hit notes • ← / → to swap fighter • Q to quit", True, (180, 200, 220))

        self.screen.blit(title, (self.width // 2 - title.get_width() // 2, 60))
        self.screen.blit(subtitle, (self.width // 2 - subtitle.get_width() // 2, 150))
        self.screen.blit(controls, (self.width // 2 - controls.get_width() // 2, 190))

        fighter_name = self.character_options[self.character_index]["name"]
        label = self.font.render(fighter_name, True, (255, 255, 255))
        self.screen.blit(label, (self.width // 2 - label.get_width() // 2, 330))

        if self.character_portrait is not None:
            portrait_x = self.width // 2 - 100
            portrait_y = 220
            self.screen.blit(self.character_portrait, (portrait_x, portrait_y))

        if self.logo is not None:
            self.screen.blit(self.logo, (self.width // 2 - 115, 420))

        pygame.display.flip()

    def draw_playfield(self):
        self.screen.fill((12, 17, 27))

        for lane_index in range(4):
            x = lane_index * self.lane_width
            pygame.draw.rect(self.screen, (24, 30, 46), (x, 0, self.lane_width, self.height), 2)
            pygame.draw.rect(self.screen, (60, 75, 110), (x + 10, self.hit_line_y - 10, self.lane_width - 20, 20), 2)

        hit_line = pygame.Rect(0, self.hit_line_y, self.width, 4)
        pygame.draw.rect(self.screen, (255, 220, 90), hit_line)

        for note in self.notes:
            pygame.draw.circle(self.screen, note["color"], (int(note["x"]), int(note["y"])), note["radius"])
            pygame.draw.circle(self.screen, (255, 255, 255), (int(note["x"]), int(note["y"])), note["radius"] // 2, 2)

        score_text = self.font.render(f"Score: {self.score}", True, (255, 215, 100))
        combo_text = self.font.render(f"Combo: x{self.combo}", True, (130, 230, 190))
        miss_text = self.font.render(f"Misses: {self.misses}/5", True, (255, 120, 120))
        self.screen.blit(score_text, (20, 20))
        self.screen.blit(combo_text, (20, 60))
        self.screen.blit(miss_text, (20, 100))

        if self.hit_feedback > 0:
            pulse = min(1.0, self.hit_feedback / 0.2)
            color = (255, 255, 255)
            marker = self.small_font.render("Perfect!" if self.combo >= 3 else "Nice!", True, color)
            x = self.width // 2 - marker.get_width() // 2
            y = self.height // 2 - 40
            alpha = int(255 * pulse)
            marker.set_alpha(alpha)
            self.screen.blit(marker, (x, y))

        if self.character_portrait is not None:
            self.screen.blit(self.character_portrait, (self.width - 220, self.height - 230))

        pygame.display.flip()

    def draw_game_over(self):
        self.screen.fill((18, 12, 18))
        title = self.title_font.render("Game Over", True, (255, 100, 110))
        score_text = self.font.render(f"Final Score: {self.score}", True, (255, 255, 255))
        combo_text = self.font.render(f"Best Combo: x{self.max_combo}", True, (130, 230, 190))
        prompt = self.font.render("Press SPACE to restart", True, (220, 220, 220))
        self.screen.blit(title, (self.width // 2 - title.get_width() // 2, 120))
        self.screen.blit(score_text, (self.width // 2 - score_text.get_width() // 2, 210))
        self.screen.blit(combo_text, (self.width // 2 - combo_text.get_width() // 2, 255))
        self.screen.blit(prompt, (self.width // 2 - prompt.get_width() // 2, 300))
        pygame.display.flip()

    def draw(self):
        if self.state == "menu":
            self.draw_menu()
        elif self.state == "playing":
            self.draw_playfield()
        elif self.state == "game_over":
            self.draw_game_over()

    def run(self):
        while self.running:
            dt = self.clock.tick(60) / 1000.0
            self.handle_events()
            self.update(dt)
            self.draw()

        pygame.quit()


def main():
    game = BeatStrikeGame()
    game.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
