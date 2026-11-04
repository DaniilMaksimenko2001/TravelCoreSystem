using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class PaymentsPage : Page
    {
        public PaymentsPage()
        {
            InitializeComponent();
            Loaded += async (_, _) => await LoadAsync();
        }

        private async Task LoadAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var payments = await PaymentsService.GetAllAsync();
                PaymentsGrid.ItemsSource = payments;
                EmptyState.Visibility = payments.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
                StatusText.Text = $"Показано платежей: {payments.Count}";
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    PaymentsGrid.ItemsSource = null;
                    EmptyState.Visibility = Visibility.Visible;
                    EmptyState.Text = "Данные не загружены.";
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = "Не удалось загрузить платежи.";
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void SetBusy(bool busy)
        {
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            RefreshButton.IsEnabled = !busy;
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e) => await LoadAsync();
    }
}
