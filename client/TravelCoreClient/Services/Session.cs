using System;
using System.Collections.Generic;
using System.Text;
using System.IdentityModel.Tokens.Jwt;

namespace TravelCoreClient.Services
{
    public static class Session
    {
        public static string? Token { get; private set; }
        public static string? Username { get; private set; }
        public static string? Role { get; private set; }
        public static string RoleDisplayName => Role?.ToLowerInvariant() switch
        {
            "admin" => "Администратор",
            "manager" => "Менеджер",
            "accountant" => "Бухгалтер",
            "viewer" => "Только просмотр",
            _ => Role ?? "Роль не указана"
        };
        public static bool IsAuthenticated => !string.IsNullOrEmpty(Token);

        public static event Action? Changed;
        public static void Start(string token)
        {
            Token = token;
            var jwt = new JwtSecurityTokenHandler().ReadJwtToken(token);
            // имена claim'ов должны совпадать с теми, что кладёт backend
            Username = jwt.Claims.FirstOrDefault(c => c.Type == "sub")?.Value;
            Role = jwt.Claims.FirstOrDefault(c => c.Type == "role")?.Value;
            Changed?.Invoke();
        }

        public static void Clear()
        {
            Token = Username = Role = null;
            Changed?.Invoke();
        }

        public static bool IsInRole(params string[] roles) =>
            Role is not null && roles.Contains(Role, StringComparer.OrdinalIgnoreCase);
    }
}
