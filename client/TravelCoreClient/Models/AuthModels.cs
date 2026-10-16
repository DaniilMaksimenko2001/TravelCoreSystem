using System;
using System.Collections.Generic;
using System.Text;
using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    class AuthModels
    {
    }
    public record LoginRequest(
        [property: JsonPropertyName("username")] string Username,
        [property: JsonPropertyName("password")] string Password);
    public record UserResponse(
        [property: JsonPropertyName("id")] int Id,
        [property: JsonPropertyName("username")] string Username,
        [property: JsonPropertyName("name")] string Name,
        [property: JsonPropertyName("surname")] string Surname,
        [property: JsonPropertyName("role")] string Role);
    public record TokenResponse(
        [property: JsonPropertyName("access_token")] string AccessToken,
        [property: JsonPropertyName("token_type")] string TokenType,
        [property: JsonPropertyName("user")] UserResponse User);
}
