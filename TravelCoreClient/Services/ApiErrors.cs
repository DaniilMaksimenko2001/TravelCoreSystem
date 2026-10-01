using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

namespace TravelCoreClient.Services
{
    public static class ApiErrors
    {
        // для исключений
        public static string Describe(Exception ex) => ex switch
        {
            ApiException api => api.Message,
            HttpRequestException { InnerException: SocketException { SocketErrorCode: SocketError.ConnectionRefused } }
                => "Сервер недоступен. Проверьте, что backend запущен (127.0.0.1:8000).",

            HttpRequestException { StatusCode: HttpStatusCode code }
                => DescribeStatus(code),

            HttpRequestException
                => "Не удалось связаться с сервером. Проверьте подключение.",

            TaskCanceledException
                => "Сервер не ответил вовремя. Повторите попытку.",

            JsonException
                => "Сервер вернул данные в неожиданном формате.",

            _ => $"Непредвиденная ошибка: {ex.Message}"
        };

        // выбрасывает ApiException с текстом сервера, если ответ с ошибкой
        public static async Task ThrowIfErrorAsync(HttpResponseMessage resp)
        {
            if (resp.IsSuccessStatusCode) return;
            throw new ApiException(resp.StatusCode, await DescribeAsync(resp));
        }

        // при 401 пользователя уже вернули на логин, сообщение не нужно
        public static bool IsUnauthorized(Exception ex) =>
            ex is ApiException { StatusCode: HttpStatusCode.Unauthorized };

        // для ответов, которые пришли с кодом ошибки
        public static async Task<string> DescribeAsync(HttpResponseMessage resp)
        {
            var detail = await ReadDetailAsync(resp);
            var general = DescribeStatus(resp.StatusCode);
            return string.IsNullOrWhiteSpace(detail) ? general : $"{general}\n{detail}";
        }

        private static string DescribeStatus(HttpStatusCode code) => code switch
        {
            HttpStatusCode.BadRequest => "Некорректный запрос.",
            HttpStatusCode.Unauthorized => "Требуется вход в систему.",
            HttpStatusCode.Forbidden => "Недостаточно прав для этого действия.",
            HttpStatusCode.NotFound => "Данные не найдены.",
            HttpStatusCode.Conflict => "Конфликт данных (возможно, запись уже существует).",
            HttpStatusCode.UnprocessableEntity => "Некорректные данные.",
            >= HttpStatusCode.InternalServerError => "Ошибка на сервере. Попробуйте позже.",
            _ => $"Ошибка запроса ({(int)code})."
        };

        // FastAPI возвращает {"detail": "текст"} или {"detail": [{"loc": [...], "msg": "..."}]}
        private static async Task<string?> ReadDetailAsync(HttpResponseMessage resp)
        {
            try
            {
                var body = await resp.Content.ReadAsStringAsync();
                using var doc = JsonDocument.Parse(body);

                if (!doc.RootElement.TryGetProperty("detail", out var detail)) return null;

                if (detail.ValueKind == JsonValueKind.String)
                    return detail.GetString();

                if (detail.ValueKind == JsonValueKind.Array)
                {
                    var sb = new StringBuilder();
                    foreach (var item in detail.EnumerateArray())
                    {
                        if (item.TryGetProperty("msg", out var msg))
                            sb.AppendLine("• " + msg.GetString());
                    }
                    return sb.ToString().TrimEnd();
                }
            }
            catch { /* тело не JSON: покажем только общий текст */ }
            return null;
        }
    }
}
