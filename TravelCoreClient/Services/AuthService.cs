using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text;
using TravelCoreClient.Models;
using System.Text.Json;


namespace TravelCoreClient.Services
{
    public static class AuthService
    {
        public static async Task<(bool ok, string? error)> LoginAsync(string username, string password)
        {
            try
            {
                var resp = await ApiClient.Http.PostAsJsonAsync("auth/login",
                    new LoginRequest(username, password));

                if (resp.StatusCode == HttpStatusCode.Unauthorized)
                    return (false, "Неверный логин или пароль");

                if (!resp.IsSuccessStatusCode)
                    return (false, await ApiErrors.DescribeAsync(resp));

                var token = await resp.Content.ReadFromJsonAsync<TokenResponse>();
                if (token is null || string.IsNullOrEmpty(token.AccessToken))
                    return (false, "Сервер не вернул токен");

                Session.Start(token.AccessToken);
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
