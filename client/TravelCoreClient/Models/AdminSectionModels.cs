using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    public sealed class PaymentReadDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("booking_id")] public int BookingId { get; set; }
        [JsonPropertyName("public_id")] public string PublicId { get; set; } = "";
        [JsonPropertyName("amount")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal Amount { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "";
        [JsonPropertyName("status")] public string Status { get; set; } = "";
        [JsonPropertyName("is_test")] public bool IsTest { get; set; }
        [JsonPropertyName("requires_manual_review")] public bool RequiresManualReview { get; set; }
        [JsonPropertyName("created_at")] public DateTime CreatedAt { get; set; }
        [JsonPropertyName("updated_at")] public DateTime UpdatedAt { get; set; }
        [JsonPropertyName("expires_at")] public DateTime ExpiresAt { get; set; }
        [JsonPropertyName("completed_at")] public DateTime? CompletedAt { get; set; }
    }

    public sealed class BookingCountryReportDto
    {
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("country_name")] public string CountryName { get; set; } = "";
        [JsonPropertyName("bookings_total")] public int BookingsTotal { get; set; }
        [JsonPropertyName("bookings_confirmed")] public int BookingsConfirmed { get; set; }
        [JsonPropertyName("bookings_cancelled")] public int BookingsCancelled { get; set; }
        [JsonPropertyName("revenue")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal Revenue { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "";
    }

    public sealed class UserReadDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("username")] public string Username { get; set; } = "";
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("surname")] public string Surname { get; set; } = "";
        [JsonPropertyName("patronym")] public string? Patronym { get; set; }
        [JsonPropertyName("email")] public string Email { get; set; } = "";
        [JsonPropertyName("role")] public string Role { get; set; } = "";
        [JsonPropertyName("is_active")] public bool IsActive { get; set; }
        [JsonPropertyName("created_at")] public DateTime CreatedAt { get; set; }
        [JsonPropertyName("updated_at")] public DateTime UpdatedAt { get; set; }
    }
}
