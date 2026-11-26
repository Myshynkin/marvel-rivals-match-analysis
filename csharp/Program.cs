using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading.Tasks;

namespace MinimalMatchDumper
{
    class Program
    {
        // === НАСТРОЙКИ ===
        const string API_BASE = "https://marvelrivalsapi.com";
        static readonly string API_KEY = Environment.GetEnvironmentVariable("MARVEL_API_KEY") ?? "";

        // Старт с игрока (ник или UID), если не используем SEED_MATCH_UID
        static readonly string SEED_PLAYER = Environment.GetEnvironmentVariable("MARVEL_SEED_PLAYER") ?? "";

        // Опционально: старт с конкретного матча.
        // Если указано, паук возьмёт всех игроков из этого матча и начнёт с их истории.
        static readonly string SEED_MATCH_UID = Environment.GetEnvironmentVariable("MARVEL_SEED_MATCH_UID") ?? "";

        // Сколько строк хотим добавить в CSV за запуск (ограничитель)
        const int TARGET_ROWS_TO_ADD = 300;

        // Сколько страниц истории брать у каждого нового игрока
        const int HISTORY_PAGE_SIZE = 50;
        const int HISTORY_MAX_PAGES = 4;   // до ~200 матчей/игрока

        // Куда писать CSV (Excel откроет)
        static readonly string OUTPUT_DIR = Environment.GetEnvironmentVariable("MARVEL_OUTPUT_DIR") ?? Path.Combine(Directory.GetCurrentDirectory(), "data");
        static readonly string OUTPUT_FILE = Path.Combine(OUTPUT_DIR, "marvel_matches.csv");

        static async Task Main(string[] args)
        {
            if (string.IsNullOrWhiteSpace(API_KEY) || (string.IsNullOrWhiteSpace(SEED_PLAYER) && string.IsNullOrWhiteSpace(SEED_MATCH_UID)))
            {
                Console.Error.WriteLine("Set MARVEL_API_KEY and MARVEL_SEED_PLAYER or MARVEL_SEED_MATCH_UID.");
                return;
            }
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            ServicePointManager.Expect100Continue = false;

            Directory.CreateDirectory(OUTPUT_DIR);

            using (var http = CreateHttp())
            {
                // Загружаем уже сохранённые match_uid (чтобы не дублировать)
                var saved = LoadSavedMatchIds(OUTPUT_FILE);
                int existingCount = saved.Count;

                Console.WriteLine($"[INIT] Уже есть строк (уникальных матчей): {existingCount}");

                // Очереди/кэши паука
                var playerQueue = new Queue<string>();
                var visitedPlayers = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

                // 1) Пытаемся стартовать с матча, если задан
                if (!string.IsNullOrWhiteSpace(SEED_MATCH_UID))
                {
                    Console.WriteLine($"[INIT] Пытаемся стартовать с матча {SEED_MATCH_UID}...");
                    var seedEnv = await GetMatch(http, SEED_MATCH_UID);
                    var seedPlayers = seedEnv?.match_details?.match_players;

                    if (seedPlayers != null && seedPlayers.Count > 0)
                    {
                        Console.WriteLine($"[INIT] Стартуем с матча {SEED_MATCH_UID}, игроков в матче: {seedPlayers.Count}");
                        foreach (var p in seedPlayers)
                        {
                            var uidStr = p.player_uid.ToString();
                            if (!visitedPlayers.Contains(uidStr))
                            {
                                playerQueue.Enqueue(uidStr);
                            }
                        }
                    }
                    else
                    {
                        Console.WriteLine($"[INIT] Не удалось загрузить стартовый матч {SEED_MATCH_UID}, fallback к SEED_PLAYER...");
                    }
                }

                // 2) Если очередь всё ещё пуста — стартуем с SEED_PLAYER
                if (playerQueue.Count == 0 && !string.IsNullOrWhiteSpace(SEED_PLAYER))
                {
                    Console.WriteLine($"[INIT] Стартуем с игрока {SEED_PLAYER}");
                    playerQueue.Enqueue(SEED_PLAYER);
                }

                if (playerQueue.Count == 0)
                {
                    Console.WriteLine("[ERROR] Нет стартовой точки (ни SEED_MATCH_UID, ни SEED_PLAYER).");
                    return;
                }

                int added = 0;                 // сколько новых строк добавили в этом запуске
                int checkedMatches = 0;        // сколько матчей вообще проверили в этом запуске

                EnsureHeaderExists(OUTPUT_FILE);

                while (playerQueue.Count > 0 && added < TARGET_ROWS_TO_ADD)
                {
                    var playerQuery = playerQueue.Dequeue();
                    if (!visitedPlayers.Add(playerQuery))
                        continue;

                    Console.WriteLine($"[PLAYER] Берём историю игрока: {playerQuery}");

                    // История матчей игрока
                    var matchIds = await GetHistoryMatchUids(http, playerQuery, HISTORY_PAGE_SIZE, HISTORY_MAX_PAGES);

                    if (matchIds.Count == 0)
                    {
                        Console.WriteLine($"[PLAYER] У игрока {playerQuery} нет матчей или не удалось получить историю.");
                        continue;
                    }

                    foreach (var mu in matchIds)
                    {
                        if (added >= TARGET_ROWS_TO_ADD)
                            break;

                        checkedMatches++;
                        Console.WriteLine($"[MATCH-CHECK] #{checkedMatches} Проверяем матч {mu} (из истории игрока {playerQuery})");

                        if (saved.Contains(mu))
                        {
                            Console.WriteLine($"[SKIP] Матч {mu} уже есть в CSV, пропускаем.");
                            continue; // уже есть в CSV
                        }

                        var env = await GetMatch(http, mu);
                        var md = env?.match_details;
                        if (md == null || md.match_players == null)
                        {
                            Console.WriteLine($"[SKIP] Не удалось получить детали матча {mu}.");
                            continue;
                        }

                        // Только Competitive
                        var modeName = md.game_mode?.game_mode_name ?? "";
                        if (!modeName.Equals("Competitive", StringComparison.OrdinalIgnoreCase))
                        {
                            Console.WriteLine($"[SKIP] Матч {mu} режим '{modeName}', не Competitive.");
                            continue;
                        }

                        // Главные герои по командам (по максимальному play_time)
                        var team0 = new List<int>();
                        var team1 = new List<int>();
                        bool team0Win = false, team1Win = false;

                        foreach (var p in md.match_players)
                        {
                            var main = GetMainHeroId(p);
                            if (p.camp == 0) team0.Add(main);
                            else team1.Add(main);

                            if (p.is_win == 1)
                            {
                                if (p.camp == 0) team0Win = true;
                                else team1Win = true;
                            }
                        }

                        // Уникальные списки и сортировка для стабильности
                        var team0Set = string.Join(";", new HashSet<int>(team0).OrderBy(x => x));
                        var team1Set = string.Join(";", new HashSet<int>(team1).OrderBy(x => x));
                        int team0WinInt = team0Win ? 1 : 0;

                        // Сохраняем строку
                        AppendCsv(OUTPUT_FILE, new[]
                        {
                            md.match_uid,
                            team0WinInt.ToString(),
                            team0Set,
                            team1Set
                        });

                        saved.Add(md.match_uid);
                        added++;

                        int rowNumber = existingCount + added; // глобальный номер строки (без учёта заголовка)
                        Console.WriteLine(
                            $"[SAVE] Строка #{rowNumber}: match_uid={md.match_uid}, team0_win={team0WinInt}, источник игрок={playerQuery}");

                        // Расширяем фронт: добавим игроков в очередь (их UID как строку)
                        foreach (var p in md.match_players)
                        {
                            var uidStr = p.player_uid.ToString();
                            if (!visitedPlayers.Contains(uidStr))
                                playerQueue.Enqueue(uidStr);
                        }
                    }
                }

                Console.WriteLine($"[DONE] Добавлено новых строк: {added}. Всего строк теперь: {existingCount + added}. Файл: {OUTPUT_FILE}");
            }
        }

        // === HTTP/JSON ===
        static HttpClient CreateHttp()
        {
            var h = new HttpClientHandler
            {
                AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate,
                AllowAutoRedirect = true,
                UseProxy = false
            };
            var http = new HttpClient(h, disposeHandler: true);
            http.Timeout = TimeSpan.FromSeconds(40);
            http.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36");
            http.DefaultRequestHeaders.TryAddWithoutValidation("Accept", "application/json,text/plain,*/*");
            http.DefaultRequestHeaders.TryAddWithoutValidation("x-api-key", API_KEY);
            return http;
        }

        static async Task<string> GetString(HttpClient http, string url)
        {
            using (var resp = await http.GetAsync(url))
            {
                resp.EnsureSuccessStatusCode();
                return await resp.Content.ReadAsStringAsync();
            }
        }

        static T Deserialize<T>(string json)
        {
            var ser = new DataContractJsonSerializer(typeof(T));
            using (var ms = new MemoryStream(Encoding.UTF8.GetBytes(json)))
                return (T)ser.ReadObject(ms);
        }

        // === МОДЕЛИ ===
        [DataContract]
        class GameMode
        {
            [DataMember] public int game_mode_id;
            [DataMember] public string game_mode_name;
        }

        [DataContract]
        class PlayerHero
        {
            [DataMember] public int hero_id;
            [DataMember(EmitDefaultValue = false)] public double play_time;
        }

        [DataContract]
        class MatchPlayer
        {
            [DataMember] public long player_uid;
            [DataMember] public string nick_name;
            [DataMember] public int camp;         // 0 / 1
            [DataMember] public int cur_hero_id;
            [DataMember] public int is_win;       // 1 / 0
            [DataMember(EmitDefaultValue = false)] public List<PlayerHero> player_heroes;
        }

        [DataContract]
        class MatchDetails
        {
            [DataMember] public string match_uid;
            [DataMember] public GameMode game_mode;
            [DataMember] public List<MatchPlayer> match_players;
        }

        [DataContract]
        class MatchEnvelope
        {
            [DataMember] public MatchDetails match_details;
        }

        [DataContract]
        class MatchHistoryItem
        {
            [DataMember] public string match_uid;
        }

        [DataContract]
        class Pagination
        {
            [DataMember] public bool has_more;
            [DataMember] public int page;
        }

        [DataContract]
        class HistoryEnvelope
        {
            [DataMember] public List<MatchHistoryItem> match_history;
            [DataMember] public Pagination pagination;
        }

        // === ЛОГИКА ===
        static int GetMainHeroId(MatchPlayer p)
        {
            if (p.player_heroes == null || p.player_heroes.Count == 0)
                return p.cur_hero_id;

            var best = p.player_heroes[0];
            for (int i = 1; i < p.player_heroes.Count; i++)
                if (p.player_heroes[i].play_time > best.play_time)
                    best = p.player_heroes[i];
            return best.hero_id;
        }

        static async Task<List<string>> GetHistoryMatchUids(HttpClient http, string playerQuery, int pageSize, int maxPages)
        {
            var list = new List<string>();
            for (int page = 1; page <= maxPages; page++)
            {
                var url = $"{API_BASE}/api/v2/player/{Uri.EscapeDataString(playerQuery)}/match-history?limit={pageSize}&page={page}";
                string json;
                try
                {
                    json = await GetString(http, url);
                }
                catch
                {
                    Console.WriteLine($"[ERROR] Не удалось получить историю игрока {playerQuery} на странице {page}.");
                    break;
                }

                // Пробуем envelope
                try
                {
                    var env = Deserialize<HistoryEnvelope>(json);
                    if (env?.match_history != null)
                    {
                        foreach (var it in env.match_history)
                            if (!string.IsNullOrEmpty(it.match_uid))
                                list.Add(it.match_uid);

                        if (env.pagination != null && !env.pagination.has_more)
                            break;

                        continue;
                    }
                }
                catch
                {
                    // попробуем массив
                }

                // Пробуем массив
                try
                {
                    var arr = Deserialize<List<MatchHistoryItem>>(json);
                    if (arr != null)
                    {
                        foreach (var it in arr)
                            if (!string.IsNullOrEmpty(it.match_uid))
                                list.Add(it.match_uid);
                        // без has_more — идём дальше, выходим по пустоте/ошибке
                        continue;
                    }
                }
                catch
                {
                    Console.WriteLine($"[ERROR] Формат истории игрока {playerQuery} на странице {page} не распознан.");
                    break;
                }
            }
            return list;
        }

        static async Task<MatchEnvelope> GetMatch(HttpClient http, string matchUid)
        {
            var url = $"{API_BASE}/api/v1/match/{Uri.EscapeDataString(matchUid)}";
            try
            {
                var json = await GetString(http, url);
                return Deserialize<MatchEnvelope>(json);
            }
            catch
            {
                Console.WriteLine($"[ERROR] Не удалось получить матч {matchUid}.");
                return null;
            }
        }

        // === CSV ===
        static void EnsureHeaderExists(string path)
        {
            if (!File.Exists(path))
            {
                File.WriteAllText(path,
                    "match_uid,team0_win,team0_main_heroes,team1_main_heroes\r\n",
                    new UTF8Encoding(true));
            }
        }

        static void AppendCsv(string path, string[] cells)
        {
            var line = string.Join(",", cells.Select(CsvEscape));
            File.AppendAllText(path, line + "\r\n", new UTF8Encoding(true));
        }

        static string CsvEscape(string s)
        {
            if (s == null) return "";
            bool needQuotes = s.Contains(',') || s.Contains(';') || s.Contains('"') ||
                              s.Contains('\n') || s.Contains('\r') || s.Contains(' ');
            var t = s.Replace("\"", "\"\"");
            return needQuotes ? $"\"{t}\"" : t;
        }

        static HashSet<string> LoadSavedMatchIds(string path)
        {
            var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (!File.Exists(path)) return set;

            foreach (var line in File.ReadLines(path, new UTF8Encoding(true)))
            {
                if (string.IsNullOrWhiteSpace(line)) continue;
                if (line.StartsWith("match_uid")) continue; // header

                var id = ParseFirstCsvCell(line);
                if (!string.IsNullOrEmpty(id))
                    set.Add(id);
            }
            return set;
        }

        static string ParseFirstCsvCell(string line)
        {
            if (line.Length == 0) return null;

            if (line[0] != '"')
            {
                int idx = line.IndexOf(',');
                return idx >= 0 ? line.Substring(0, idx) : line;
            }

            // в кавычках
            var sb = new StringBuilder();
            for (int i = 1; i < line.Length; i++)
            {
                char c = line[i];
                if (c == '"')
                {
                    if (i + 1 < line.Length && line[i + 1] == '"')
                    {
                        sb.Append('"');
                        i++;
                        continue;
                    }
                    break; // закрывающая кавычка
                }
                sb.Append(c);
            }
            return sb.ToString();
        }
    }
}
