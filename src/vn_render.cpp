#include "vn_engine.hpp"

#include "soft_ui.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>

namespace lr {
namespace {

constexpr int kScreenW = 480;
constexpr int kScreenH = 272;

void fill(SDL_Renderer *r, int x, int y, int w, int h, std::uint8_t cr, std::uint8_t cg, std::uint8_t cb,
          std::uint8_t ca) {
    SDL_Rect rect{x, y, w, h};
    SDL_SetRenderDrawColor(r, cr, cg, cb, ca);
    SDL_RenderFillRect(r, &rect);
}

std::string lower_str(std::string s) {
    for (char &c : s)
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s;
}

std::size_t utf8_snap_len(const std::string &s, std::size_t budget) {
    if (budget >= s.size())
        return s.size();
    std::size_t n = budget;
    while (n > 0 && (static_cast<unsigned char>(s[n]) & 0xC0u) == 0x80u)
        --n;
    return n;
}

Rgba character_dialogue_color(const std::string &speaker, bool dark_bg, Rgba fallback) {
    if (speaker.empty())
        return fallback;
    const std::string s = lower_str(speaker);
    if (s.find("minase") != std::string::npos)
        return dark_bg ? Rgba{244, 226, 186, 255} : Rgba{112, 82, 28, 255};
    if (s.find("imari") != std::string::npos)
        return dark_bg ? Rgba{252, 206, 182, 255} : Rgba{148, 72, 42, 255};
    if (s.find("kitami") != std::string::npos)
        return dark_bg ? Rgba{236, 198, 246, 255} : Rgba{114, 48, 134, 255};
    if (s.find("takashiro") != std::string::npos)
        return dark_bg ? Rgba{255, 202, 196, 255} : Rgba{152, 54, 48, 255};
    if (s.find("saeki") != std::string::npos)
        return dark_bg ? Rgba{208, 226, 252, 255} : Rgba{42, 78, 138, 255};
    if (s.find("shiraki") != std::string::npos)
        return dark_bg ? Rgba{204, 238, 212, 255} : Rgba{42, 112, 68, 255};
    if (s.find("yukiko") != std::string::npos)
        return dark_bg ? Rgba{248, 214, 228, 255} : Rgba{138, 62, 92, 255};
    if (s.find("nonogusa") != std::string::npos)
        return dark_bg ? Rgba{216, 236, 248, 255} : Rgba{44, 96, 128, 255};
    if (s.find("kobayashi") != std::string::npos || s.find("inoue") != std::string::npos ||
        s.find("ito") != std::string::npos)
        return dark_bg ? Rgba{232, 222, 198, 255} : Rgba{92, 78, 48, 255};
    return fallback;
}

SDL_Texture *g_blk_medallion_tex = nullptr;
SDL_Renderer *g_blk_medallion_ren = nullptr;
int g_blk_medallion_r = 0;

SDL_Texture *g_blk_watermark_tex = nullptr;
SDL_Renderer *g_blk_watermark_ren = nullptr;
int g_blk_watermark_r = 0;

void blend_px(std::uint32_t *buf, int w, int h, int x, int y, Rgba c) {
    if (x < 0 || y < 0 || x >= w || y >= h || c.a == 0)
        return;
    std::uint32_t &dst = buf[y * w + x];
    const std::uint32_t da = (dst >> 24) & 0xFFu;
    if (da == 0 || c.a == 255) {
        dst = (static_cast<std::uint32_t>(c.a) << 24) | (static_cast<std::uint32_t>(c.r) << 16) |
              (static_cast<std::uint32_t>(c.g) << 8) | static_cast<std::uint32_t>(c.b);
        return;
    }
    const std::uint32_t dr = (dst >> 16) & 0xFFu;
    const std::uint32_t dg = (dst >> 8) & 0xFFu;
    const std::uint32_t db = dst & 0xFFu;
    const std::uint32_t sa = c.a;
    const std::uint32_t inv = 255u - sa;
    const std::uint32_t oa = sa + (da * inv) / 255u;
    const std::uint32_t or_ = (c.r * sa + dr * inv) / 255u;
    const std::uint32_t og = (c.g * sa + dg * inv) / 255u;
    const std::uint32_t ob = (c.b * sa + db * inv) / 255u;
    dst = (oa << 24) | (or_ << 16) | (og << 8) | ob;
}

void draw_line_buf(std::uint32_t *buf, int w, int h, int x0, int y0, int x1, int y1, Rgba c) {
    int dx = std::abs(x1 - x0), sx = (x0 < x1) ? 1 : -1;
    int dy = -std::abs(y1 - y0), sy = (y0 < y1) ? 1 : -1;
    int err = dx + dy;
    for (;;) {
        blend_px(buf, w, h, x0, y0, c);
        if (x0 == x1 && y0 == y1)
            break;
        const int e2 = err * 2;
        if (e2 >= dy) {
            err += dy;
            x0 += sx;
        }
        if (e2 <= dx) {
            err += dx;
            y0 += sy;
        }
    }
}

void fill_disk_buf(std::uint32_t *buf, int w, int h, int cx, int cy, int rad, Rgba c) {
    for (int dy = -rad; dy <= rad; ++dy) {
        const int dx = static_cast<int>(std::sqrt(static_cast<float>(std::max(0, rad * rad - dy * dy))));
        for (int x = cx - dx; x <= cx + dx; ++x)
            blend_px(buf, w, h, x, cy + dy, c);
    }
}

void draw_ring_buf(std::uint32_t *buf, int w, int h, int cx, int cy, int rad, Rgba c) {
    constexpr int kSegs = 36;
    int px = cx + rad;
    int py = cy;
    for (int i = 1; i <= kSegs; ++i) {
        const float a = static_cast<float>(i) * (6.2831853f / kSegs);
        const int nx = cx + static_cast<int>(std::round(std::cos(a) * rad));
        const int ny = cy + static_cast<int>(std::round(std::sin(a) * rad));
        draw_line_buf(buf, w, h, px, py, nx, ny, c);
        px = nx;
        py = ny;
    }
}

SDL_Texture *get_blk_watermark_tex(SDL_Renderer *r, int outer_r) {
    outer_r = std::max(14, std::min(44, outer_r));
    if (g_blk_watermark_tex != nullptr && (g_blk_watermark_ren != r || g_blk_watermark_r != outer_r)) {
        SDL_DestroyTexture(g_blk_watermark_tex);
        g_blk_watermark_tex = nullptr;
    }
    if (g_blk_watermark_tex != nullptr)
        return g_blk_watermark_tex;
    // 96x96 (16px-aligned width for PSP GU, 36 KB VRAM — replaces 62 DrawLine + trig/frame!)
    constexpr int kS = 96;
    std::vector<std::uint32_t> px(kS * kS, 0u);
    const int cx = kS / 2, cy = kS / 2;
    const Rgba arc_c{138, 42, 42, 62};
    draw_ring_buf(px.data(), kS, kS, cx, cy, outer_r, arc_c);
    draw_ring_buf(px.data(), kS, kS, cx, cy, std::max(6, outer_r - 7), arc_c);
    const int wr = std::max(6, outer_r - 7);
    for (int t = 0; t < 2; ++t) {
        const float off = (t == 0) ? -1.5707963f : 1.5707963f;
        for (int i = 0; i < 3; ++i) {
            const float a0 = off + static_cast<float>(i) * 2.0943951f;
            const float a1 = off + static_cast<float>((i + 1) % 3) * 2.0943951f;
            draw_line_buf(px.data(), kS, kS, cx + static_cast<int>(std::round(std::cos(a0) * wr)),
                          cy + static_cast<int>(std::round(std::sin(a0) * wr)),
                          cx + static_cast<int>(std::round(std::cos(a1) * wr)),
                          cy + static_cast<int>(std::round(std::sin(a1) * wr)), arc_c);
        }
    }
    g_blk_watermark_tex = SDL_CreateTexture(r, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STATIC, kS, kS);
    if (g_blk_watermark_tex != nullptr) {
        SDL_UpdateTexture(g_blk_watermark_tex, nullptr, px.data(), kS * 4);
        SDL_SetTextureBlendMode(g_blk_watermark_tex, SDL_BLENDMODE_BLEND);
        g_blk_watermark_ren = r;
        g_blk_watermark_r = outer_r;
    }
    return g_blk_watermark_tex;
}

SDL_Texture *get_blk_medallion_tex(SDL_Renderer *r, int med_r) {
    med_r = std::max(16, std::min(36, med_r));
    if (g_blk_medallion_tex != nullptr && (g_blk_medallion_ren != r || g_blk_medallion_r != med_r)) {
        SDL_DestroyTexture(g_blk_medallion_tex);
        g_blk_medallion_tex = nullptr;
    }
    if (g_blk_medallion_tex != nullptr)
        return g_blk_medallion_tex;
    // 80x80 (16px-aligned width for PSP GU, 25 KB VRAM — replaces ~263 DrawLine + trig/frame!)
    constexpr int kS = 80;
    std::vector<std::uint32_t> px(kS * kS, 0u);
    const int cx = kS / 2, cy = kS / 2;
    fill_disk_buf(px.data(), kS, kS, cx, cy, med_r, {30, 26, 18, 228});
    draw_ring_buf(px.data(), kS, kS, cx, cy, med_r, {104, 80, 34, 235});
    draw_ring_buf(px.data(), kS, kS, cx, cy, med_r - 1, {218, 182, 88, 240});
    draw_ring_buf(px.data(), kS, kS, cx, cy, med_r - 3, {164, 132, 60, 200});
    const int sr = med_r - 4;
    for (int t = 0; t < 2; ++t) {
        const float off = (t == 0) ? -1.5707963f : 1.5707963f;
        for (int i = 0; i < 3; ++i) {
            const float a0 = off + static_cast<float>(i) * 2.0943951f;
            const float a1 = off + static_cast<float>((i + 1) % 3) * 2.0943951f;
            const int x0 = cx + static_cast<int>(std::round(std::cos(a0) * sr));
            const int y0 = cy + static_cast<int>(std::round(std::sin(a0) * sr));
            const int x1 = cx + static_cast<int>(std::round(std::cos(a1) * sr));
            const int y1 = cy + static_cast<int>(std::round(std::sin(a1) * sr));
            draw_line_buf(px.data(), kS, kS, x0 + 1, y0 + 1, x1 + 1, y1 + 1, {92, 70, 28, 220});
            draw_line_buf(px.data(), kS, kS, x0, y0, x1, y1, {232, 198, 106, 245});
        }
    }
    const int inner_r = std::max(10, med_r / 2 - 2);
    fill_disk_buf(px.data(), kS, kS, cx, cy, inner_r, {36, 30, 20, 240});
    draw_ring_buf(px.data(), kS, kS, cx, cy, inner_r, {214, 178, 86, 240});
    g_blk_medallion_tex = SDL_CreateTexture(r, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STATIC, kS, kS);
    if (g_blk_medallion_tex != nullptr) {
        SDL_UpdateTexture(g_blk_medallion_tex, nullptr, px.data(), kS * 4);
        SDL_SetTextureBlendMode(g_blk_medallion_tex, SDL_BLENDMODE_BLEND);
        g_blk_medallion_ren = r;
        g_blk_medallion_r = med_r;
    }
    return g_blk_medallion_tex;
}

} // namespace

void VnEngine::clear_render_fx_textures() {
    if (g_blk_medallion_tex != nullptr) {
        SDL_DestroyTexture(g_blk_medallion_tex);
        g_blk_medallion_tex = nullptr;
        g_blk_medallion_ren = nullptr;
        g_blk_medallion_r = 0;
    }
    if (g_blk_watermark_tex != nullptr) {
        SDL_DestroyTexture(g_blk_watermark_tex);
        g_blk_watermark_tex = nullptr;
        g_blk_watermark_ren = nullptr;
        g_blk_watermark_r = 0;
    }
}

void VnEngine::render_choices(float elapsed) const {
    (void)elapsed;
    if (pending_choices_.empty())
        return;
    SoftText &st = soft_text();
    const int count = static_cast<int>(pending_choices_.size());
    const int bw = 444;
    const int gap = 9;
    const int x = (kScreenW - bw) / 2;
    const int text_max_w = bw - 64;

    struct Layout {
        std::vector<std::string> lines;
        int font_sz{};
        int line_h{};
        int bh{};
    };
    std::vector<Layout> layouts(static_cast<std::size_t>(count));
    int total_h = 0;
    for (int i = 0; i < count; ++i) {
        const std::string &lbl = pending_choices_[static_cast<std::size_t>(i)].text;
        Layout &ly = layouts[static_cast<std::size_t>(i)];
        ly.font_sz = 11;
        ly.line_h = 14;
        ly.lines = st.wrap_px(lbl, text_max_w, ly.font_sz, FontKind::Body);
        if (ly.lines.size() > 1u) {
            ly.font_sz = 10;
            ly.line_h = 13;
            ly.lines = st.wrap_px(lbl, text_max_w, ly.font_sz, FontKind::Body);
        }
        if (ly.lines.empty())
            ly.lines.push_back(lbl);
        const int max_lines = (count >= 3) ? 4 : 5;
        if (static_cast<int>(ly.lines.size()) > max_lines) {
            ly.lines.resize(static_cast<std::size_t>(max_lines));
        }
        ly.bh = std::max(32, 12 + static_cast<int>(ly.lines.size()) * ly.line_h);
        total_h += ly.bh;
        if (i > 0)
            total_h += gap;
    }

    const int max_stack_h = kScreenH - 42;
    int start_y = (224 - total_h) / 2;
    if (start_y + total_h > max_stack_h)
        start_y = max_stack_h - total_h;
    if (start_y < 10)
        start_y = 10;

    ui_fill(renderer_, 0, 0, kScreenW, kScreenH, light_theme_ ? Rgba{18, 24, 46, 92} : Rgba{14, 10, 6, 118});
    int cur_y = start_y;
    for (int i = 0; i < count; ++i) {
        const bool sel = (i == choice_sel_);
        const Layout &ly = layouts[static_cast<std::size_t>(i)];
        const int y = cur_y;
        if (light_theme_) {
            const Rgba bg = sel ? Rgba{72, 122, 210, 238} : Rgba{252, 253, 255, 228};
            const Rgba outer = sel ? Rgba{255, 255, 255, 240} : Rgba{112, 152, 222, 225};
            const Rgba inner = sel ? Rgba{210, 230, 255, 165} : Rgba{180, 204, 242, 130};
            ui_draw_double_card(renderer_, x, y, bw, ly.bh, 12, bg, outer, inner, {28, 56, 118, 62});
            if (sel) {
                ui_draw_ribbon_bow(renderer_, x + 18, y + ly.bh / 2, {255, 255, 255, 220},
                                   {198, 222, 255, 255});
                ui_draw_ribbon_bow(renderer_, x + bw - 18, y + ly.bh / 2, {255, 255, 255, 220},
                                   {198, 222, 255, 255});
            }
        } else {
            const Rgba bg = sel ? Rgba{108, 72, 28, 244} : Rgba{24, 18, 13, 236};
            const Rgba outer = sel ? Rgba{246, 210, 126, 244} : Rgba{198, 154, 76, 204};
            const Rgba inner = sel ? Rgba{232, 182, 90, 132} : Rgba{146, 108, 52, 98};
            ui_draw_double_card(renderer_, x, y, bw, ly.bh, 12, bg, outer, inner, {8, 6, 4, 138});
            if (sel) {
                ui_draw_ribbon_bow(renderer_, x + 18, y + ly.bh / 2, {236, 188, 96, 240},
                                   {254, 244, 216, 255});
                ui_draw_ribbon_bow(renderer_, x + bw - 18, y + ly.bh / 2, {236, 188, 96, 240},
                                   {254, 244, 216, 255});
            }
        }
        const Rgba txt_c = (light_theme_ && !sel) ? Rgba{42, 48, 68, 255} : Rgba{252, 244, 224, 255};
        const int block_h = static_cast<int>(ly.lines.size()) * ly.line_h;
        int ty = y + (ly.bh - block_h) / 2;
        for (const std::string &ln : ly.lines) {
            st.draw_center(x + bw / 2, ty, ln, txt_c, ly.font_sz, FontKind::Body);
            ty += ly.line_h;
        }
        cur_y += ly.bh + gap;
    }

    const int hint_y = std::min(kScreenH - 24, start_y + total_h + 10);
    ui_fill_round_rect(renderer_, kScreenW / 2 - 96, hint_y, 192, 19, 9, {22, 17, 12, 210});
    st.draw_center(kScreenW / 2, hint_y + 3, "Up / Down: Choose    Confirm: Pick", {248, 250, 255, 255}, 10,
                   FontKind::Body);
}

void VnEngine::render_backlog() const {
    SoftText &st = soft_text();
    const Rgba bg = light_theme_ ? Rgba{250, 252, 255, 238} : Rgba{20, 15, 11, 242};
    const Rgba outer = light_theme_ ? Rgba{94, 138, 214, 230} : Rgba{218, 170, 84, 218};
    const Rgba inner = light_theme_ ? Rgba{168, 196, 240, 145} : Rgba{156, 118, 56, 105};
    const Rgba title_c = light_theme_ ? Rgba{58, 98, 184, 255} : Rgba{244, 206, 124, 255};
    const Rgba txt_c = light_theme_ ? Rgba{42, 48, 68, 255} : Rgba{250, 242, 224, 255};
    const Rgba muted_c = light_theme_ ? Rgba{92, 108, 144, 255} : Rgba{214, 192, 152, 255};
    const Rgba line_c = light_theme_ ? Rgba{172, 198, 238, 180} : Rgba{166, 128, 64, 148};
    const Rgba sel_bg = light_theme_ ? Rgba{216, 230, 254, 220} : Rgba{88, 60, 24, 218};

    ui_draw_double_card(renderer_, 12, 10, kScreenW - 24, kScreenH - 20, 12, bg, outer, inner,
                        {14, 16, 36, 95});
    ui_draw_ribbon_bow(renderer_, 32, 25, title_c,
                       light_theme_ ? Rgba{255, 255, 255, 255} : Rgba{255, 248, 232, 255});
    st.draw(46, 16, "Backlog", title_c, 15, FontKind::Title);
    ui_draw_prompt_bar(renderer_, 206, 25,
                       {
                           {ButtonIcon::Dpad, "Select"},
                           {ButtonIcon::Cross, "Jump/Voice"},
                           {ButtonIcon::Circle, "Close"},
                       },
                       muted_c, 10, 12);
    ui_draw_lace_divider(renderer_, 24, 37, kScreenW - 48, line_c, outer);

    if (backlog_.empty()) {
        st.draw_center(kScreenW / 2, 122, "No dialogue lines yet.", muted_c, 12, FontKind::Body);
        return;
    }

    const int n = static_cast<int>(backlog_.size());
    const int win_end = std::min(n, std::max(4, backlog_sel_ + 2));
    const int win_start = std::max(0, win_end - 4);
    int y = 44;
    for (int i = win_start; i < win_end && y < kScreenH - 28; ++i) {
        const BacklogEntry &e = backlog_[static_cast<std::size_t>(i)];
        const bool is_sel = (i == backlog_sel_);
        const auto lines = st.wrap_px(e.line, kScreenW - 78, 11, FontKind::Body);
        const int shown_lines = std::min<int>(static_cast<int>(lines.size()), 2);
        const int block_h = (e.speaker.empty() ? 4 : 18) + shown_lines * 13 + 4;
        if (is_sel)
            ui_fill_round_rect(renderer_, 24, y - 2, kScreenW - 48, block_h, 8, sel_bg);
        if (!e.speaker.empty()) {
            ui_draw_diamond(renderer_, 32, y + 7, 2, title_c);
            st.draw(40, y, e.speaker + (e.voice.empty() ? "" : "  [Voice]"), title_c, 11, FontKind::Body);
            y += 14;
        }
        for (int li = 0; li < shown_lines && y < kScreenH - 24; ++li) {
            st.draw(40, y, lines[static_cast<std::size_t>(li)], txt_c, 11, FontKind::Body);
            y += 13;
        }
        if (i + 1 < win_end && y < kScreenH - 36) {
            ui_draw_lace_divider(renderer_, 32, y + 5, kScreenW - 64, line_c, muted_c);
        }
        y += 11;
    }
}

void VnEngine::render_quick_bar(const UiTheme &theme) const {
    if (!textbox_prefs_.show_quick_bar)
        return;
    const TextBoxPalette pal = resolve_textbox_palette(theme, textbox_prefs_);
    const Rgba bg = pal.dark_bg ? Rgba{16, 20, 44, 212} : Rgba{250, 252, 255, 224};
    const Rgba out = pal.dark_bg ? Rgba{160, 162, 220, 175} : Rgba{106, 148, 216, 195};
    const Rgba idle = pal.dark_bg ? Rgba{236, 238, 252, 248} : Rgba{40, 56, 94, 248};
    const int w = 456, h = 15;
    const int x = (kScreenW - w) / 2;
    const int y = kScreenH - 15;
    ui_fill_round_rect(renderer_, x, y, w, h, 7, bg);
    ui_stroke_round_rect(renderer_, x, y, w, h, 7, out);

    auto bind_icon = [](PspBindId id) -> ButtonIcon {
        switch (id) {
        case PspBindId::Cross:
            return ButtonIcon::Cross;
        case PspBindId::Circle:
            return ButtonIcon::Circle;
        case PspBindId::Triangle:
            return ButtonIcon::Triangle;
        case PspBindId::Square:
            return ButtonIcon::Square;
        case PspBindId::LTrigger:
            return ButtonIcon::L;
        case PspBindId::RTrigger:
            return ButtonIcon::R;
        case PspBindId::Start:
            return ButtonIcon::Start;
        case PspBindId::Select:
            return ButtonIcon::Select;
        default:
            return ButtonIcon::Cross;
        }
    };

    // Reflect live remapped Controls settings so the legend always matches actual buttons.
    std::vector<PromptItem> items = {
        {ButtonIcon::Arrows, "Back/Skip"},
        {ButtonIcon::Dpad, "Voice"},
        {bind_icon(ctrl_prefs_.backlog), "Log"},
        {bind_icon(ctrl_prefs_.hide_ui), "UI"},
        {bind_icon(ctrl_prefs_.auto_mode), auto_mode_ ? "AUTO*" : "Auto"},
        {ButtonIcon::LR, "Scene"},
        {bind_icon(ctrl_prefs_.cancel), "Menu"},
    };
    ui_draw_prompt_bar_center(renderer_, kScreenW / 2, y + h / 2, items, idle, 8, 8);
}

void draw_styled_textbox(SDL_Renderer *r, const UiTheme &theme, const TextBoxPrefs &prefs,
                         const std::string &speaker, const std::string &text, float elapsed,
                         bool show_advance_prompt, bool is_end_msg, std::size_t visible_chars) {
    SoftText &st = soft_text();
    struct BypassGuiFontGuard {
        SoftText &s;
        explicit BypassGuiFontGuard(SoftText &st_) : s(st_) { s.set_bypass_gui_font(true); }
        ~BypassGuiFontGuard() { s.set_bypass_gui_font(false); }
    } bypass_guard(st);
    const TextBoxPalette pal = resolve_textbox_palette(theme, prefs);
    const FontKind body_kind = display_font_kind(prefs.display_font);
    const Rgba line_color =
        prefs.color_text ? character_dialogue_color(speaker, pal.dark_bg, pal.text) : pal.text;

    int bw = 456, bh = 80, font_sz = 12, line_h = 16, max_lines = 4;
    if (prefs.size == BoxSizeId::Compact) {
        bw = 440;
        bh = 62;
        font_sz = 11;
        line_h = 14;
        max_lines = 3;
    } else if (prefs.size == BoxSizeId::Large) {
        bw = 464;
        bh = 98;
        font_sz = 13;
        line_h = 17;
        max_lines = 5;
    }
    if (prefs.gui_font_scale >= 2) {
        line_h += 1;
        bh += max_lines;
    }

    if (prefs.style == BoxStyleId::Original) {
        // Bible Black (ActiveSoft) PC style: dark charcoal translucent panel with subtle crimson
        // magic circle watermark, antique gold double metallic border, and right-side hexagram SYS
        // medallion. Constrained to 362px in Original 4:3 mode so text never overflows the stage.
        bw = (prefs.aspect_mode == 0) ? 362 : 466;
        const int pad_x = 14;
        const int pad_y = (prefs.size == BoxSizeId::Compact) ? 9 : 11;
        // Keep medallion size bounded so taller paragraphs never squeeze the text column narrower.
        const int med_r = 34;
        const int pad_r = med_r * 2 + 14;
        const int text_max_w = std::max(120, bw - pad_x - pad_r);
        const std::vector<std::string> lines =
            is_end_msg ? std::vector<std::string>{} : st.wrap_px(text, text_max_w, font_sz, body_kind);
        const int orig_max_lines = std::max(max_lines, 7);
        const int shown_lines = is_end_msg
                                    ? 2
                                    : std::max(1, std::min(static_cast<int>(lines.size()), orig_max_lines));
        const int base_bh = (prefs.size == BoxSizeId::Compact) ? 62 : ((prefs.size == BoxSizeId::Large) ? 94 : 78);
        bh = std::max(base_bh, pad_y * 2 + shown_lines * line_h + 6);
        const int bx = (kScreenW - bw) / 2;
        const int by = kScreenH - bh - (prefs.show_quick_bar ? 15 : 4);
        const std::uint8_t bg_a =
            static_cast<std::uint8_t>(std::max(130, std::min(242, prefs.opacity_pct * 220 / 100)));

        // Base dark charcoal panel
        ui_fill(r, bx, by, bw, bh, {24, 24, 22, bg_a});

        // Subtle crimson arcane circle watermark clipped inside the left side of the textbox (1 cached draw call!)
        if (SDL_Texture *wm = get_blk_watermark_tex(r, bh / 2 - 2)) {
            SDL_Rect prev_clip{};
            const bool had_clip = (SDL_RenderIsClipEnabled(r) == SDL_TRUE);
            if (had_clip)
                SDL_RenderGetClipRect(r, &prev_clip);
            const SDL_Rect box_clip{bx + 3, by + 3, bw - 6, bh - 6};
            SDL_RenderSetClipRect(r, &box_clip);
            const int wcx = bx + 54;
            const int wcy = by + bh / 2 + 2;
            SDL_Rect wdst{wcx - 48, wcy - 48, 96, 96};
            SDL_RenderCopy(r, wm, nullptr, &wdst);
            if (had_clip)
                SDL_RenderSetClipRect(r, &prev_clip);
            else
                SDL_RenderSetClipRect(r, nullptr);
        }

        // Antique brass/gold double metallic border with corner rivets (matches PC BBLACK.EXE)
        ui_stroke_round_rect(r, bx, by, bw, bh, 0, {92, 70, 30, 240});
        ui_stroke_round_rect(r, bx + 1, by + 1, bw - 2, bh - 2, 0, {218, 182, 92, 245});
        SDL_SetRenderDrawColor(r, 246, 224, 148, 210);
        SDL_RenderDrawLine(r, bx + 1, by + 1, bx + bw - 2, by + 1);
        SDL_RenderDrawLine(r, bx + 1, by + 1, bx + 1, by + bh - 2);
        ui_stroke_round_rect(r, bx + 3, by + 3, bw - 6, bh - 6, 0, {126, 98, 44, 220});
        auto draw_rivet = [&](int rx, int ry) {
            ui_fill(r, rx - 2, ry - 2, 5, 5, {72, 54, 22, 245});
            ui_fill(r, rx - 1, ry - 1, 3, 3, {214, 178, 86, 250});
            ui_fill(r, rx - 1, ry - 1, 1, 1, {255, 242, 186, 255});
        };
        draw_rivet(bx + 2, by + 2);
        draw_rivet(bx + bw - 3, by + 2);
        draw_rivet(bx + 2, by + bh - 3);
        draw_rivet(bx + bw - 3, by + bh - 3);

        // Right-side protruding gold hexagram SYS medallion (1 cached 80x80 GU-aligned draw call!)
        const int mcx = bx + bw - med_r - 2;
        const int mcy = by + bh / 2;
        if (SDL_Texture *med = get_blk_medallion_tex(r, med_r)) {
            SDL_Rect mdst{mcx - 40, mcy - 40, 80, 80};
            SDL_RenderCopy(r, med, nullptr, &mdst);
            st.draw_center(mcx, mcy - 5, "SYS", {244, 214, 132, 255}, 9, FontKind::Title);
        }

        const Rgba pc_fill{252, 248, 240, 255};
        const Rgba pc_out{8, 6, 4, 255};
        if (!speaker.empty()) {
            const int sp_sz = std::max(11, font_sz);
            const int sw = std::max(74, st.measure_width(speaker, sp_sz, FontKind::Title) + 20);
            ui_fill(r, bx, by - 19, sw, 18,
                    {24, 22, 18, static_cast<std::uint8_t>(std::min(246, bg_a + 14))});
            ui_stroke_round_rect(r, bx, by - 19, sw, 18, 0, {92, 70, 30, 240});
            ui_stroke_round_rect(r, bx + 1, by - 18, sw - 2, 16, 0, {218, 182, 92, 245});
            st.draw_outlined(bx + 10, by - 16, speaker, {246, 216, 132, 255}, pc_out, sp_sz, FontKind::Title);
        }

        if (is_end_msg) {
            st.draw_outlined(bx + pad_x, by + pad_y + 2, "End of converted scenario.", pc_fill, pc_out,
                             font_sz, body_kind);
            st.draw_outlined(bx + pad_x, by + pad_y + line_h + 4,
                             "Press Confirm for next scene, or Back for menu.", {236, 214, 168, 255}, pc_out,
                             std::max(10, font_sz - 1), body_kind);
        } else {
            std::size_t budget = visible_chars;
            for (int i = 0; i < static_cast<int>(lines.size()) && i < orig_max_lines; ++i) {
                if (budget == 0)
                    break;
                const std::string &full_line = lines[static_cast<std::size_t>(i)];
                const int ly = by + pad_y + i * line_h;
                if (budget >= full_line.size()) {
                    budget -= full_line.size();
                    st.draw_outlined(bx + pad_x, ly, full_line, pc_fill, pc_out, font_sz, body_kind);
                } else {
                    const std::size_t snap = utf8_snap_len(full_line, budget);
                    const int clip_w = st.measure_width(full_line.substr(0, snap), font_sz, body_kind);
                    if (clip_w > 0) {
                        st.draw_outlined_clipped(bx + pad_x, ly, full_line, pc_fill, pc_out, clip_w, font_sz,
                                                 body_kind);
                    }
                    budget = 0;
                }
            }
        }
        if (show_advance_prompt) {
            const int ay = by + bh - 12 + static_cast<int>(std::sin(elapsed * 4.2f) * 1.5f);
            ui_draw_diamond(r, bx + bw - pad_r + 2, ay, 4, {236, 194, 96, 245});
        }
        return;
    }

    if (prefs.aspect_mode == 0) {
        bw = std::min(bw, 362);
    }
    const int bx = (kScreenW - bw) / 2;
    const int by = kScreenH - bh - (prefs.show_quick_bar ? 15 : 4);

    const Rgba box_shadow = pal.dark_bg
                                ? Rgba{8, 8, 22, static_cast<std::uint8_t>(prefs.opacity_pct * 85 / 100)}
                                : Rgba{24, 48, 108, static_cast<std::uint8_t>(prefs.opacity_pct * 52 / 100)};
    ui_draw_double_card(r, bx, by, bw, bh, 12, pal.bg, pal.outer, pal.inner, box_shadow);
    ui_draw_ribbon_bow(r, bx + bw / 2, by, pal.outer,
                       pal.dark_bg ? Rgba{252, 244, 222, 255} : Rgba{255, 255, 255, 255});

    const bool soft_shadow = (prefs.opacity_pct <= 55);
    const Rgba txt_shadow = pal.dark_bg ? Rgba{0, 0, 0, 185} : Rgba{255, 255, 255, 195};

    if (!speaker.empty()) {
        const int sp_sz = std::max(11, font_sz);
        const int sw = std::max(84, st.measure_width(speaker, sp_sz, FontKind::Title) + 32);
        ui_fill_round_rect(r, bx + 10, by - 20, sw, 22, 10, pal.speaker_bg);
        ui_stroke_round_rect(r, bx + 10, by - 20, sw, 22, 10, pal.outer);
        ui_draw_diamond(r, bx + 22, by - 9, 3, pal.ribbon);
        st.draw(bx + 30, by - 16, speaker, prefs.color_text ? line_color : pal.speaker_text, sp_sz,
                FontKind::Title);
    }

    const int pad_x = 18;
    const int pad_y = (prefs.size == BoxSizeId::Compact) ? 10 : 12;
    if (is_end_msg) {
        st.draw_shadow(bx + pad_x, by + pad_y + 2, "End of converted scenario.", pal.text,
                       soft_shadow ? txt_shadow : Rgba{0, 0, 0, 0}, font_sz, body_kind);
        st.draw_shadow(bx + pad_x, by + pad_y + line_h + 4, "Press Confirm for next scene, or Back for menu.",
                       pal.speaker_text, soft_shadow ? txt_shadow : Rgba{0, 0, 0, 0},
                       std::max(10, font_sz - 1), body_kind);
    } else {
        // Render each full line ONCE to a single texture and clip horizontally for typewriter reveal!
        // Zero per-character TTF rasterization, zero cache thrash, zero flicker on PSP!
        const auto lines = st.wrap_px(text, bw - pad_x * 2, font_sz, body_kind);
        std::size_t budget = visible_chars;
        for (int i = 0; i < static_cast<int>(lines.size()) && i < max_lines; ++i) {
            if (budget == 0)
                break;
            const std::string &full_line = lines[static_cast<std::size_t>(i)];
            const int ly = by + pad_y + i * line_h;
            if (budget >= full_line.size()) {
                budget -= full_line.size();
                if (soft_shadow)
                    st.draw_shadow(bx + pad_x, ly, full_line, line_color, txt_shadow, font_sz, body_kind);
                else
                    st.draw(bx + pad_x, ly, full_line, line_color, font_sz, body_kind);
            } else {
                const std::size_t snap = utf8_snap_len(full_line, budget);
                const int clip_w = st.measure_width(full_line.substr(0, snap), font_sz, body_kind);
                if (clip_w > 0) {
                    if (soft_shadow) {
                        st.draw_shadow_clipped(bx + pad_x, ly, full_line, line_color, txt_shadow, clip_w,
                                               font_sz, body_kind);
                    } else {
                        st.draw_clipped(bx + pad_x, ly, full_line, line_color, clip_w, font_sz, body_kind);
                    }
                }
                budget = 0;
            }
        }
    }

    if (show_advance_prompt) {
        const float pulse = 0.45f + 0.55f * (0.5f + 0.5f * std::sin(elapsed * 4.2f));
        const int dy = static_cast<int>(std::sin(elapsed * 4.2f) * 1.5f);
        ui_draw_diamond(r, bx + bw - 16, by + bh - 14 + dy, 4,
                        {pal.accent.r, pal.accent.g, pal.accent.b, static_cast<std::uint8_t>(pulse * 255.f)});
    }
}

void VnEngine::render(float elapsed, bool paused) {
    last_elapsed_ = elapsed;
    if (!paused)
        tick_playtime(elapsed);

    // Smooth camera pan offset
    int cam_dx = cam_to_x_, cam_dy = cam_to_y_;
    if (cam_start_ != -1.f) {
        if (cam_start_ < 0.f)
            cam_start_ = elapsed;
        const float ct = (elapsed - cam_start_) / std::max(0.05f, cam_dur_);
        if (ct >= 1.0f)
            cam_start_ = -1.f;
        else {
            const float ease = std::max(0.f, ct);
            cam_dx = cam_from_x_ + static_cast<int>((cam_to_x_ - cam_from_x_) * ease);
            cam_dy = cam_from_y_ + static_cast<int>((cam_to_y_ - cam_from_y_) * ease);
        }
    }
    const int bg_margin = (cam_dx != 0 || cam_dy != 0) ? 16 : 0;
    const int amode = std::max(0, std::min(2, textbox_prefs_.aspect_mode));
    constexpr int kStage43W = 362;
    constexpr int kStage43X = (kScreenW - kStage43W) / 2;

    auto draw_bg_layer = [&](SDL_Texture *tex, bool is_solid, SDL_Color solid, std::uint8_t alpha) {
        if (is_solid || tex == nullptr) {
            const int sx = (amode == 0) ? kStage43X : 0;
            const int sw = (amode == 0) ? kStage43W : kScreenW;
            fill(renderer_, sx, 0, sw, kScreenH, solid.r, solid.g, solid.b, alpha);
            return;
        }
        SDL_SetTextureAlphaMod(tex, alpha);
        if (amode == 0) {
            // Original 4:3 (centered pillarbox, zero cropping, zero stretching)
            SDL_Rect dst{kStage43X - bg_margin + cam_dx, -bg_margin + cam_dy, kStage43W + bg_margin * 2,
                         kScreenH + bg_margin * 2};
            SDL_RenderCopy(renderer_, tex, nullptr, &dst);
        } else if (amode == 1) {
            // Cropped (16:9 cover fill preserving native aspect ratio)
            int tw = 0, th = 0;
            SDL_QueryTexture(tex, nullptr, nullptr, &tw, &th);
            SDL_Rect src{0, 0, tw, th};
            if (tw > 0 && th > 0) {
                const int target_h = (tw * kScreenH) / kScreenW;
                if (target_h < th) {
                    src.y = (th - target_h) / 2;
                    src.h = target_h;
                } else {
                    const int target_w = (th * kScreenW) / kScreenH;
                    if (target_w < tw) {
                        src.x = (tw - target_w) / 2;
                        src.w = target_w;
                    }
                }
            }
            SDL_Rect dst{-bg_margin + cam_dx, -bg_margin + cam_dy, kScreenW + bg_margin * 2,
                         kScreenH + bg_margin * 2};
            SDL_RenderCopy(renderer_, tex, (tw > 0 && th > 0) ? &src : nullptr, &dst);
        } else {
            // Stretched (full 480x272)
            SDL_Rect full{-bg_margin + cam_dx, -bg_margin + cam_dy, kScreenW + bg_margin * 2,
                          kScreenH + bg_margin * 2};
            SDL_RenderCopy(renderer_, tex, nullptr, &full);
        }
    };

    fill(renderer_, 0, 0, kScreenW, kScreenH, 0, 0, 0, 255);

    if (bg_fade_active_) {
        if (bg_fade_start_ < 0.f)
            bg_fade_start_ = elapsed;
        const float t = (elapsed - bg_fade_start_) / std::max(0.05f, bg_fade_dur_);
        if (t >= 1.0f) {
            clear_prev_bg();
            if (!blackout_)
                draw_bg_layer(bg_texture_, bg_is_solid_, bg_solid_, 255);
        } else {
            const float clamped = std::max(0.f, t);
            draw_bg_layer(prev_bg_texture_, prev_bg_is_solid_, prev_bg_solid_, 255);
            draw_bg_layer(bg_texture_, bg_is_solid_, bg_solid_, static_cast<std::uint8_t>(clamped * 255.f));
        }
    } else if (!blackout_) {
        draw_bg_layer(bg_texture_, bg_is_solid_, bg_solid_, 255);
    }

    if (!blackout_ && !bg_is_solid_) {
        // Count active sprites and check if multiple characters share x=0 (stacked at center).
        int active_count = 0;
        bool all_centered = true;
        for (const CharSlot &s : chars_) {
            if (s.texture == nullptr)
                continue;
            ++active_count;
            if (std::abs(s.x) > 20)
                all_centered = false;
        }
        int visible_idx = 0;
        const float char_fade_dur = 0.24f * effects_speed_mul(textbox_prefs_.effects_speed);
        for (std::size_t i = 0; i < chars_.size();) {
            CharSlot &slot = chars_[i];
            if (slot.texture == nullptr) {
                ++i;
                continue;
            }
            std::uint8_t alpha = 255;
            if (textbox_prefs_.screen_effects && slot.fade_start != -1.f) {
                if (slot.fade_start < 0.f)
                    slot.fade_start = elapsed;
                const float ct = (elapsed - slot.fade_start) / std::max(0.06f, char_fade_dur);
                if (ct < 1.f)
                    alpha = static_cast<std::uint8_t>(std::max(0.f, ct) * 255.f);
            }
            if (slot.move_start != -1.f) {
                if (slot.move_start < 0.f)
                    slot.move_start = elapsed;
                const float mt = (elapsed - slot.move_start) / std::max(0.05f, slot.move_dur);
                if (mt >= 1.0f) {
                    slot.x = slot.move_to_x;
                    slot.y = slot.move_to_y;
                    slot.move_start = -1.f;
                    if (slot.leaving) {
                        SDL_DestroyTexture(slot.texture);
                        chars_.erase(chars_.begin() + static_cast<std::ptrdiff_t>(i));
                        continue;
                    }
                } else {
                    const float e = std::max(0.f, mt);
                    slot.x = slot.move_from_x + static_cast<int>((slot.move_to_x - slot.move_from_x) * e);
                    slot.y = slot.move_from_y + static_cast<int>((slot.move_to_y - slot.move_from_y) * e);
                    if (slot.leaving)
                        alpha = static_cast<std::uint8_t>((1.f - e) * 255.f);
                }
            }
            SDL_SetTextureAlphaMod(slot.texture, alpha);
            int cx = kScreenW / 2;
            if (active_count >= 2 && all_centered) {
                // Auto-distribute simultaneous sprites cleanly inside the active stage!
                if (active_count == 2) {
                    cx = (visible_idx == 0) ? ((amode == 0) ? 176 : 148) : ((amode == 0) ? 304 : 332);
                } else {
                    const int span = (amode == 0) ? 228 : 296;
                    cx = (kScreenW - span) / 2 + (span * visible_idx) / std::max(1, active_count - 1);
                }
            } else {
                // Softly scale & clamp PC 800px offsets so extreme values never clip off-screen.
                const int clamped_x = std::max(-320, std::min(320, slot.x));
                const int spread = (amode == 0) ? 110 : 145;
                cx = kScreenW / 2 + (clamped_x * spread) / 320;
            }
            if (active_count >= 2) {
                const int edge = (amode == 0) ? 118 : 96;
                cx = std::max(edge, std::min(kScreenW - edge, cx));
            }
            cx += cam_dx / 2;
            const int dst_y = kScreenH - slot.h + slot.bottom_pad + slot.y * kScreenH / 600 + cam_dy / 2;
            SDL_Rect dst{cx - slot.w / 2, dst_y, slot.w, slot.h};
            SDL_RenderCopy(renderer_, slot.texture, nullptr, &dst);
            ++visible_idx;
            ++i;
        }
    }

    // Subtle @Tone atmosphere veil
    if (tone_type_ == "monochrome") {
        fill(renderer_, 0, 0, kScreenW, kScreenH, 40, 44, 52, 86);
    } else if (tone_type_ == "negative" || tone_type_ == "mono_negative") {
        fill(renderer_, 0, 0, kScreenW, kScreenH, 22, 18, 56, 108);
    }

    if (flash_active_) {
        if (flash_start_ < 0.f)
            flash_start_ = elapsed;
        const float ft = (elapsed - flash_start_) / std::max(0.05f, flash_dur_);
        if (ft >= 1.0f)
            flash_active_ = false;
        else {
            const std::uint8_t fa = static_cast<std::uint8_t>((1.0f - std::max(0.f, ft)) * 220.f);
            fill(renderer_, 0, 0, kScreenW, kScreenH, flash_color_.r, flash_color_.g, flash_color_.b, fa);
        }
    }

    if (backlog_open_) {
        render_backlog();
        return;
    }

    if (choosing_) {
        render_choices(elapsed);
        return;
    }

    // Fast-forward Skip Mode stepping (frozen when paused)
    if (!paused && skip_mode_ && waiting_ && !choosing_ && !backlog_open_) {
        if (elapsed - last_skip_step_ >= 0.06f) {
            last_skip_step_ = elapsed;
            waiting_ = false;
            run_until_pause();
        }
    }

    if (ui_hidden_)
        return;

    // Typewriter reveal (optionally synced to live voice line duration) & Auto Mode progression
    std::size_t vis_chars = line_.size();
    float cps = text_speed_cps(textbox_prefs_.text_speed);
    if (textbox_prefs_.voice_sync && last_voice_dur_sec_ > 0.25f && !line_.empty() && cps > 0.f &&
        !skip_mode_) {
        cps = std::max(14.f, static_cast<float>(line_.size()) / (last_voice_dur_sec_ * 0.90f));
    }
    const bool in_transition = bg_fade_active_;
    if (!paused && !in_transition && waiting_ && !line_fully_shown_ && cps > 0.f) {
        if (line_start_elapsed_ < 0.f)
            line_start_elapsed_ = elapsed;
        const float dt = std::max(0.f, elapsed - line_start_elapsed_);
        const std::size_t calc = std::max<std::size_t>(1u, static_cast<std::size_t>(dt * cps));
        if (calc >= line_.size()) {
            line_fully_shown_ = true;
            line_done_elapsed_ = elapsed;
        } else {
            vis_chars = calc;
        }
    } else if (!paused && !in_transition && waiting_ && line_fully_shown_ && line_done_elapsed_ < 0.f) {
        line_done_elapsed_ = elapsed;
    }

    // Auto Mode: always works when toggled with START (even if Settings auto_speed is 0/default -> 2.6s),
    // and waits for active voice lines to finish before starting the reading pause!
    const float raw_auto = auto_mode_delay_sec(textbox_prefs_.auto_speed);
    const float auto_delay = auto_mode_ ? (raw_auto > 0.f ? raw_auto : 2.6f) : raw_auto;
    if (!paused && !in_transition && auto_mode_ && auto_delay > 0.f && waiting_ && line_fully_shown_ && !choosing_ &&
        !backlog_open_) {
        if (textbox_prefs_.auto_wait_voice && is_voice_playing()) {
            // Keep resetting the post-voice pause clock until the voice line finishes speaking.
            line_done_elapsed_ = elapsed;
        } else if (elapsed - line_done_elapsed_ >= auto_delay) {
            waiting_ = false;
            run_until_pause();
            // Prevent 1-frame flash of the new line using the previous line's vis_chars.
            vis_chars = line_fully_shown_ ? line_.size() : 0u;
            if (++lines_since_autosave_ >= 25) {
                lines_since_autosave_ = 0;
                save_progress();
            }
        }
    }

    const UiTheme &theme = (active_theme_ != nullptr)
                               ? *active_theme_
                               : get_theme(light_theme_ ? ThemeId::SoraSky8Bit : ThemeId::NightRabbit);
    if (!in_transition) {
        draw_styled_textbox(renderer_, theme, textbox_prefs_, speaker_, line_, elapsed,
                            waiting_ && line_fully_shown_, ended_, vis_chars);
        render_quick_bar(theme);
    }

    // Top-right translucent status pill (scenario + Auto/Skip + Log)
    SoftText &st = soft_text();
    if (textbox_prefs_.show_status_pill) {
        const TextBoxPalette pal = resolve_textbox_palette(theme, textbox_prefs_);
        const Rgba pill_bg = pal.dark_bg ? Rgba{18, 14, 10, 210} : Rgba{252, 253, 255, 206};
        const Rgba pill_out = pal.dark_bg ? Rgba{218, 176, 86, 185} : Rgba{120, 158, 224, 180};
        const Rgba muted_c = pal.dark_bg ? Rgba{236, 218, 178, 255} : Rgba{94, 110, 148, 255};
        const bool show_auto = (auto_mode_ && auto_delay > 0.f);
        const int pw = (show_auto || skip_mode_) ? 166 : 124;
        ui_fill_round_rect(renderer_, kScreenW - pw - 10, 6, pw, 18, 9, pill_bg);
        ui_stroke_round_rect(renderer_, kScreenW - pw - 10, 6, pw, 18, 9, pill_out);
        std::string pill_sc = current_scenario_;
        if (pill_sc.size() > 10u)
            pill_sc = pill_sc.substr(0, 9u) + "..";
        st.draw(kScreenW - pw, 9, pill_sc, muted_c, 10, FontKind::Body);
        if (skip_mode_)
            st.draw(kScreenW - 88, 9, "Skip", pal.accent, 10, FontKind::Body);
        else if (show_auto)
            st.draw(kScreenW - 88, 9, "Auto", pal.accent, 10, FontKind::Body);
        st.draw(kScreenW - 50, 9, "Log", pal.accent, 10, FontKind::Body);
    }

    // Bible Black PC riveted metallic date/location plaque (right corner)
    if (textbox_prefs_.style == BoxStyleId::Original && !plaque_location_.empty()) {
        const int loc_w = st.measure_width(plaque_location_, 11, FontKind::Title);
        const int date_w = st.measure_width(plaque_date_, 10, FontKind::Title);
        const int pw = std::max(108, std::min(196, std::max(loc_w, date_w + 26) + 22));
        const int ph = 34;
        const int px = kScreenW - pw - 10;
        const int py = textbox_prefs_.show_status_pill ? 28 : 8;

        // Charcoal slate backing + pewter/antique-gold riveted frame
        ui_fill(renderer_, px, py, pw, ph, {26, 26, 24, 224});
        ui_stroke_round_rect(renderer_, px, py, pw, ph, 0, {72, 66, 54, 240});
        ui_stroke_round_rect(renderer_, px + 1, py + 1, pw - 2, ph - 2, 0, {188, 178, 152, 235});
        ui_stroke_round_rect(renderer_, px + 2, py + 2, pw - 4, ph - 4, 0, {146, 122, 68, 200});

        // 4 corner rivets
        auto draw_rivet = [&](int rx, int ry) {
            fill(renderer_, rx - 2, ry - 2, 4, 4, 96, 94, 88, 245);
            fill(renderer_, rx - 1, ry - 1, 2, 2, 220, 216, 204, 250);
        };
        draw_rivet(px + 2, py + 2);
        draw_rivet(px + pw - 3, py + 2);
        draw_rivet(px + 2, py + ph - 3);
        draw_rivet(px + pw - 3, py + ph - 3);

        // Decorative slotted screw dial on bottom-right corner
        const int scx = px + pw - 10;
        const int scy = py + ph - 8;
        auto fill_disk = [&](int cx, int cy, int rad, Rgba c) {
            SDL_SetRenderDrawColor(renderer_, c.r, c.g, c.b, c.a);
            for (int dy = -rad; dy <= rad; ++dy) {
                const int dx = static_cast<int>(std::sqrt(std::max(0, rad * rad - dy * dy)));
                SDL_RenderDrawLine(renderer_, cx - dx, cy + dy, cx + dx, cy + dy);
            }
        };
        fill_disk(scx, scy, 9, {74, 62, 34, 245});
        fill_disk(scx, scy, 8, {188, 174, 134, 245});
        fill_disk(scx, scy, 6, {124, 122, 118, 250});
        SDL_SetRenderDrawColor(renderer_, 32, 30, 28, 255);
        SDL_RenderDrawLine(renderer_, scx - 3, scy + 4, scx + 3, scy - 4);
        SDL_RenderDrawLine(renderer_, scx - 2, scy + 4, scx + 4, scy - 4);

        // Location & date text
        st.draw_outlined_clipped(px + 9, py + 4, plaque_location_, {250, 248, 240, 255}, {8, 6, 4, 255},
                                 pw - 18, 11, FontKind::Title);
        if (!plaque_date_.empty()) {
            st.draw_outlined_clipped(px + 9, py + 17, plaque_date_, {242, 224, 172, 255}, {8, 6, 4, 255},
                                     pw - 26, 10, FontKind::Title);
        }
    }

    // Soft floating toast notification (Q.Save / Q.Load / Rollback / Skip stop)
    if (!toast_msg_.empty() && elapsed < toast_until_) {
        const int tw = std::max(108, st.measure_width(toast_msg_, 10, FontKind::Body) + 26);
        ui_fill_round_rect(renderer_, 14, 8, tw, 20, 10, {36, 136, 102, 228});
        st.draw_center(14 + tw / 2, 11, toast_msg_, {255, 255, 255, 255}, 10, FontKind::Body);
    }
}

} // namespace lr
