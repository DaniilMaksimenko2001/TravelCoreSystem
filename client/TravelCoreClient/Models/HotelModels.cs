using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    public class HotelDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("city")] public string City { get; set; } = "";
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("stars")] public int Stars { get; set; }
        [JsonPropertyName("price_per_night")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal PricePerNight { get; set; }
        [JsonPropertyName("is_active")] public bool IsActive { get; set; }

        [JsonIgnore] public string CountryName { get; set; } = "";
        [JsonIgnore] public string IsActiveDisplay => IsActive ? "Да" : "Нет";
    }
}
