using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    public sealed class UserCreateRequest
    {
        [JsonPropertyName("username")] public string Username { get; set; } = "";
        [JsonPropertyName("password")] public string Password { get; set; } = "";
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("surname")] public string Surname { get; set; } = "";
        [JsonPropertyName("patronym")] public string? Patronym { get; set; }
        [JsonPropertyName("email")] public string Email { get; set; } = "";
        [JsonPropertyName("role")] public string Role { get; set; } = "";
    }
}
