using System;
using System.Collections.Generic;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class ClientsService
    {
        public static async Task<ClientDto> GetByIdAsync(int id)
        {
            using var response = await ApiClient.Http.GetAsync($"clients/{id}");
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadFromJsonAsync<ClientDto>()
                ?? throw new JsonException("The server returned an empty client response.");
        }

        public static async Task<List<ClientDto>> GetAllAsync()
        {
            var resp = await ApiClient.Http.GetAsync("clients");
            await ApiErrors.ThrowIfErrorAsync(resp);
            return await resp.Content.ReadFromJsonAsync<List<ClientDto>>() ?? new();
        }

        public static async Task<ClientDto?> CreateAsync(ClientRequest request)
        {
            var resp = await ApiClient.Http.PostAsJsonAsync("clients", request);
            await ApiErrors.ThrowIfErrorAsync(resp);
            return await resp.Content.ReadFromJsonAsync<ClientDto>();
        }

        public static async Task UpdateAsync(int id, ClientRequest request)
        {
            var resp = await ApiClient.Http.PutAsJsonAsync($"clients/{id}", request);
            await ApiErrors.ThrowIfErrorAsync(resp);
        }

        public static async Task DeleteAsync(int id)
        {
            var resp = await ApiClient.Http.DeleteAsync($"clients/{id}");
            await ApiErrors.ThrowIfErrorAsync(resp);
        }
    }
}
