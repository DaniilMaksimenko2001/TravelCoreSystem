using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Models;
using TravelCoreClient.Services;
using TravelCoreClient;

namespace TravelCoreClient
{
    public partial class ClientsPage : Page
    {
        private List<ClientDto> _all = new();
        private bool _busy;

        public ClientsPage()
        {
            InitializeComponent();
            Loaded += async (_, _) => await LoadAsync();
        }

        private ClientDto? Selected => ClientsGrid.SelectedItem as ClientDto;

        // ---------- загрузка и фильтр ----------

        private async Task LoadAsync()
        {
            SetBusy(true);
            try
            {
                _all = await ClientsService.GetAllAsync();
                ApplyFilter();
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void ApplyFilter()
        {
            var q = SearchBox.Text.Trim();
            IEnumerable<ClientDto> list = _all;

            if (q.Length > 0)
            {
                list = _all.Where(c =>
                    Contains(c.Surname, q) || Contains(c.Name, q) || Contains(c.Email, q) ||
                    Contains(c.Phone, q) || Contains(c.Passport, q));
            }

            var result = list.ToList();
            ClientsGrid.ItemsSource = result;
            StatusText.Text = q.Length == 0
                ? $"Клиентов: {_all.Count}"
                : $"Найдено: {result.Count} из {_all.Count}";
        }

        private static bool Contains(string? value, string q) =>
            value?.Contains(q, StringComparison.CurrentCultureIgnoreCase) == true;

        // ---------- состояние интерфейса ----------

        private void SetBusy(bool busy)
        {
            _busy = busy;
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            AddButton.IsEnabled = RefreshButton.IsEnabled = !busy;
            UpdateButtons();
        }

        private void UpdateButtons()
        {
            EditButton.IsEnabled = DeleteButton.IsEnabled = !_busy && Selected is not null;
        }

        private void ShowError(Exception ex)
        {
            if (ApiErrors.IsUnauthorized(ex)) return;   // уже вернули на экран входа
            MessageBox.Show(ApiErrors.Describe(ex), "Клиенты",
                MessageBoxButton.OK, MessageBoxImage.Warning);
        }

        // ---------- обработчики ----------

        private void ClientsGrid_SelectionChanged(object sender, SelectionChangedEventArgs e) =>
            UpdateButtons();

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (ClientsGrid is null) return;   // событие может прийти при инициализации
            ApplyFilter();
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e) => await LoadAsync();

        // форма открывается в том же Frame; при возврате сработает Loaded и список обновится
        private void Add_Click(object sender, RoutedEventArgs e) =>
            NavigationService?.Navigate(new ClientEditPage());

        private void Edit_Click(object sender, RoutedEventArgs e) => EditSelected();

        private void ClientsGrid_DoubleClick(object sender, MouseButtonEventArgs e) => EditSelected();

        private void EditSelected()
        {
            var client = Selected;
            if (client is null) return;
            NavigationService?.Navigate(new ClientEditPage(client));
        }

        private async void Delete_Click(object sender, RoutedEventArgs e)
        {
            var client = Selected;
            if (client is null) return;

            var answer = MessageBox.Show(
                $"Удалить клиента {client.Surname} {client.Name}?", "Подтверждение",
                MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes) return;

            SetBusy(true);
            try
            {
                await ClientsService.DeleteAsync(client.Id);
            }
            catch (Exception ex)
            {
                ShowError(ex);
                SetBusy(false);
                return;
            }

            await LoadAsync();
        }
    }
}