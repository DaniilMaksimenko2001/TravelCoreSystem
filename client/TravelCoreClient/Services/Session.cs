
using System;
using System.IdentityModel.Tokens.Jwt;
using System.Linq;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class Session
    {
        public static string? Token { get; private set; }
        public static string? Username { get; private set; }
        public static string? Role { get; private set; }
        public static UserResponse? User { get; private set; }

        public static string FullName =>
            User is null
                ? Username ?? "Пользователь"
                : $"{User.Name} {User.Surname}".Trim();

        public static string RoleDisplayName => Role?.ToLowerInvariant() switch
        {
            "admin" => "Администратор",
            "manager" => "Менеджер",
            "accountant" => "Бухгалтер",
            "viewer" => "Только просмотр",
            _ => Role ?? "Роль не указана"
        };

        public static bool IsAuthenticated =>
            !string.IsNullOrEmpty(Token);

        public static event Action? Changed;

        public static void Start(string token, UserResponse user)
        {
            Token = token;
            User = user;

            var jwt = new JwtSecurityTokenHandler().ReadJwtToken(token);

            Username = user.Username;
            Role = !string.IsNullOrWhiteSpace(user.Role)
                ? user.Role
                : jwt.Claims.FirstOrDefault(c => c.Type == "role")?.Value;

            Changed?.Invoke();
        }

        public static void Clear()
        {
            Token = null;
            Username = null;
            Role = null;
            User = null;

            Changed?.Invoke();
        }

        public static bool IsInRole(params string[] roles) =>
            Role is not null &&
            roles.Contains(Role, StringComparer.OrdinalIgnoreCase);
    }
}
