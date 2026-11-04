using System.Net.Http.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class PaymentsService
    {
        public static async Task<List<PaymentReadDto>> GetAllAsync()
        {
            using var response = await ApiClient.Http.GetAsync("payments");
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadFromJsonAsync<List<PaymentReadDto>>() ?? new();
        }
    }
}
