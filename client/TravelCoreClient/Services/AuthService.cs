
using System;
using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Threading.Tasks;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class AuthService
    {
        public static async Task<(bool ok, string? error)> LoginAsync(
            string username, string password)
        {
            try
            {
                var resp = await ApiClient.Http.PostAsJsonAsync(
                    "auth/login",
                    new LoginRequest(username, password));

                if (resp.StatusCode == HttpStatusCode.Unauthorized)
                    return (false, "Неверный логин или пароль");

                if (!resp.IsSuccessStatusCode)
                    return (false, await ApiErrors.DescribeAsync(resp));

                var response =
                    await resp.Content.ReadFromJsonAsync<TokenResponse>();

                if (response is null ||
                    string.IsNullOrWhiteSpace(response.AccessToken))
                    return (false, "Сервер не вернул токен");

                if (response.User is null)
                    return (false, "Сервер не вернул данные пользователя");

                Session.Start(response.AccessToken, response.User);

                return (true, null);
            }
            catch (Exception ex) when (ex is HttpRequestException
                                           or TaskCanceledException
                                           or JsonException
                                           or ArgumentException)
            {
                return (false, ApiErrors.Describe(ex));
            }
        }

        public static void Logout() => Session.Clear();
    }
}
